// Appended in the disposable test tree only. Nothing calls a real browser,
// exchanges a code, or opens a user account. URL/state never leave this process.
pub(crate) fn portable_probe() {
    let mode = std::env::args().nth(1).unwrap();
    let expected = match mode.as_str() {
        "manual" => Some("1"),
        "default" => None,
        "off" => Some("0"),
        "invalid" => Some("false"),
        _ => panic!("invalid test mode"),
    };
    assert!(std::env::var("CODEX_PORTABLE_MANUAL_LOGIN").ok().as_deref() == expected);
    assert!(std::env::var_os("PORTABLE_PROBE_PARENT_ONLY").is_none());
    assert!(std::env::var_os("GITHUB_ACTIONS").is_none());
    let manual = expected == Some("1");
    assert_eq!(codex_login::manual_chatgpt_login(), manual);
    let home = std::path::PathBuf::from(std::env::var_os("CODEX_HOME").unwrap());
    assert_eq!(
        home.canonicalize().unwrap(),
        std::env::current_dir().unwrap().canonicalize().unwrap()
    );
    assert!(!home.join("auth.json").exists());
    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_time()
        .build()
        .unwrap();
    let count = rt.block_on(portable_probe_flow(home.clone()));
    assert_eq!(count, if manual { 0 } else { 6 });
    assert!(!home.join("auth.json").exists());
    println!(
        "READY {mode} pid={} frames=10 links=10 callbacks={count}",
        std::process::id()
    );
    std::io::Write::flush(&mut std::io::stdout()).unwrap();
    let mut line = String::new();
    std::io::stdin().read_line(&mut line).unwrap();
    // Windows PowerShell may initialize redirected input with a UTF-8 BOM.
    // Allow just that prefix; reject EOF, wrong messages and extra whitespace.
    let wire = match line.as_str() {
        "finish\n" => "ascii",
        "\u{feff}finish\n" => "bom",
        _ => std::process::exit(64),
    };
    println!("DONE pid={} wire={wire}", std::process::id());
}

async fn portable_probe_flow(home: std::path::PathBuf) -> usize {
    use crate::AppServerTarget;
    use codex_app_server_client::RemoteAppServerEndpoint;
    use std::time::Duration;
    let endpoint = RemoteAppServerEndpoint::WebSocket {
        websocket_url: "ws://127.0.0.1:1".into(),
        auth_token: None,
    };
    let manual = codex_login::manual_chatgpt_login();
    let mut count = 0;
    let mut seen = std::collections::HashSet::new();
    for (target, local) in [
        (AppServerTarget::Embedded, true),
        (
            AppServerTarget::LocalDaemon {
                endpoint: endpoint.clone(),
                allow_embedded_fallback: true,
            },
            true,
        ),
        (
            AppServerTarget::LocalDaemon {
                endpoint: endpoint.clone(),
                allow_embedded_fallback: false,
            },
            true,
        ),
        (AppServerTarget::Remote { endpoint }, false),
        (AppServerTarget::Cloud, false),
    ] {
        let (draw_tx, mut draw_rx) = tokio::sync::broadcast::channel(8);
        let renderer = FrameRequester::new(draw_tx);
        let state = RwLock::new(SignInState::PickMode);
        for attempt in ["initial", "again"] {
            // Same no-browser server setting as the real account processor;
            // only the issuer, client, and ephemeral port are fixture inputs.
            let mut opts = codex_login::ServerOptions::new(
                home.clone(),
                "portable-test".into(),
                None,
                codex_login::AuthCredentialsStoreMode::File,
                codex_login::AuthKeyringBackendKind::Direct,
                codex_login::test_support::transport_default_auth_route_config(),
            );
            opts.issuer = "https://example.invalid".into();
            opts.port = 0;
            opts.open_browser = false;
            let server = codex_login::run_login_server(opts).unwrap();
            let link = &server.auth_url;
            assert!(link.starts_with("https://example.invalid/oauth/authorize?"));
            let parsed = url::Url::parse(link).unwrap();
            let q = parsed
                .query_pairs()
                .collect::<std::collections::BTreeMap<_, _>>();
            assert!(
                q["redirect_uri"]
                    == format!("http://127.0.0.1:{}/auth/callback", server.actual_port)
            );
            assert!(q["code_challenge_method"] == "S256");
            for key in ["state", "code_challenge"] {
                assert!(q[key].len() == 43 && seen.insert(q[key].to_string()));
            }
            let before = count;
            show_chatgpt_login_in_browser(
                &target,
                &state,
                &renderer,
                ContinueInBrowserState {
                    login_id: attempt.into(),
                    auth_url: link.clone(),
                },
                |observed| {
                    assert!(observed == link);
                    count += 1;
                    Ok(())
                },
            );
            tokio::time::timeout(Duration::from_secs(3), draw_rx.recv())
                .await
                .unwrap()
                .unwrap();
            assert_eq!(count - before, usize::from(local && !manual));
            assert!(
                matches!(&*state.read().unwrap(), SignInState::ChatGptContinueInBrowser(s)
                if s.auth_url == *link && s.login_id == attempt)
            );
            server.cancel();
            let result = tokio::time::timeout(Duration::from_secs(3), server.block_until_done())
                .await
                .unwrap();
            assert!(result.is_err());
        }
    }
    count
}
