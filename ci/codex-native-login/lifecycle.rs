// Only compiled as an integration test in the disposable pinned checkout.
// Mirrors cli/tests/login.rs and login/tests/suite/auth_refresh.rs. No browser,
// user account, real provider or change to the CLI's validation machinery.
use codex_config::types::AuthCredentialsStoreMode;
use codex_login::AuthKeyringBackendKind;
use codex_login::AuthManager;
use codex_login::REFRESH_TOKEN_URL_OVERRIDE_ENV_VAR;
use codex_login::REVOKE_TOKEN_URL_OVERRIDE_ENV_VAR;
use codex_login::load_auth_dot_json;
use codex_login::token_data::TokenData;
use codex_protocol::auth::RefreshTokenFailedReason;
use serde_json::json;
use std::env;
use std::fs;
use std::path::Path;
use std::path::PathBuf;
use std::process::Command;
use wiremock::Mock;
use wiremock::MockServer;
use wiremock::ResponseTemplate;
use wiremock::matchers::body_partial_json;
use wiremock::matchers::method;
use wiremock::matchers::path;

fn stored(home: &Path, issuer: &str) -> TokenData {
    let record = load_auth_dot_json(
        home,
        AuthCredentialsStoreMode::File,
        AuthKeyringBackendKind::default(),
    )
    .unwrap()
    .unwrap();
    assert!(record.openai_api_key.is_none() && record.last_refresh.is_some());
    let tokens = record.tokens.unwrap();
    assert!(tokens.oauth_provenance.as_ref().unwrap().issuer == issuer);
    assert!(
        tokens
            .login_owner_id
            .as_deref()
            .is_some_and(|id| !id.is_empty())
    );
    tokens
}

async fn issue(server: &MockServer, home: &Path, exe: &Path, generation: u8) -> TokenData {
    let issuer = server.uri();
    let mut expected = vec![];
    if generation == 2 {
        Mock::given(method("POST"))
            .and(path("/oauth/revoke"))
            .and(body_partial_json(json!({"token":"fixture-refresh-1"})))
            .respond_with(ResponseTemplate::new(200))
            .expect(1)
            .mount(server)
            .await;
        expected.push("/oauth/revoke");
    }
    let next = format!("fixture-refresh-{generation}");
    for (route, body) in [
        (
            "/api/accounts/deviceauth/usercode",
            json!({
                "device_auth_id":"fixture-device", "user_code":"TEST-ONLY", "interval":"0"
            }),
        ),
        (
            "/api/accounts/deviceauth/token",
            json!({
                "authorization_code":"fixture-approval", "code_challenge":"fixture-challenge",
                "code_verifier":"fixture-verifier"
            }),
        ),
        (
            "/oauth/token",
            json!({
                // Inert empty-claims fixture used in upstream's CLI integration test.
                "id_token":"eyJhbGciOiJub25lIn0.e30.c2ln",
                "access_token":format!("fixture-access-{generation}"), "refresh_token":next
            }),
        ),
    ] {
        Mock::given(method("POST"))
            .and(path(route))
            .respond_with(ResponseTemplate::new(200).set_body_json(body))
            .expect(1)
            .mount(server)
            .await;
        expected.push(route);
    }
    let run = |args: &[&str]| {
        Command::new(exe)
            .current_dir(home)
            .env("CODEX_HOME", home)
            .env(
                REVOKE_TOKEN_URL_OVERRIDE_ENV_VAR,
                format!("{issuer}/oauth/revoke"),
            )
            .env(
                REFRESH_TOKEN_URL_OVERRIDE_ENV_VAR,
                format!("{issuer}/oauth/token"),
            )
            .args(args)
            .output()
            .unwrap()
    };
    let result = run(&["login", "--device-auth", "--experimental_issuer", &issuer]);
    assert!(result.status.success());
    assert!(String::from_utf8_lossy(&result.stderr).contains("Successfully logged in"));
    let status = run(&["login", "status"]);
    assert!(status.status.success());
    assert!(String::from_utf8_lossy(&status.stderr).contains("Logged in using ChatGPT"));
    let received = server.received_requests().await.unwrap();
    assert!(received.iter().map(|r| r.url.path()).eq(expected));
    server.verify().await;
    server.reset().await;
    let tokens = stored(home, &issuer);
    assert!(tokens.refresh_token == next);
    tokens
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn local_expiry_cycle() {
    assert!(env::var("GITHUB_ACTIONS").as_deref() == Ok("true"));
    assert!(env::var_os(REFRESH_TOKEN_URL_OVERRIDE_ENV_VAR).is_none());
    let work = PathBuf::from(env::var_os("RUNNER_TEMP").unwrap()).join("p");
    let exe = work.join("test package/cores/codex/codex.exe");
    let home = work.join("provider-home");
    fs::create_dir(&home).unwrap();
    // Upstream tests use a file instead of a log directory. All terminal
    // output stays in anonymous pipes; only disposable fixture state persists.
    let log = home.join("no-logs");
    fs::write(&log, "").unwrap();
    let config = format!(
        "cli_auth_credentials_store = \"file\"\nlog_dir = {}\n",
        serde_json::to_string(&log).unwrap()
    );
    fs::write(home.join("config.toml"), config).unwrap();
    let server = MockServer::start().await;
    assert!(server.address().ip().is_loopback());
    assert!(server.uri() == format!("http://127.0.0.1:{}", server.address().port()));
    let first = issue(&server, &home, &exe, 1).await;

    let record = home.join("auth.json");
    let before = fs::read(&record).unwrap();
    // Use the real manager and the loopback provenance it just persisted.
    Mock::given(method("POST"))
        .and(path("/oauth/token"))
        .and(body_partial_json(
            json!({"grant_type":"refresh_token","refresh_token":"fixture-refresh-1"}),
        ))
        .respond_with(
            ResponseTemplate::new(401)
                .set_body_json(json!({"error":{"code":"refresh_token_expired"}})),
        )
        .expect(1)
        .mount(&server)
        .await;
    let manager = AuthManager::shared(
        home.clone(),
        false,
        AuthCredentialsStoreMode::File,
        None,
        None,
        AuthKeyringBackendKind::default(),
        codex_login::test_support::transport_default_auth_route_config(),
    )
    .await;
    assert!(manager.auth_cached().unwrap().get_token_data().unwrap() == first);
    let failure = manager.refresh_token_from_authority().await.unwrap_err();
    assert!(failure.failed_reason() == Some(RefreshTokenFailedReason::Expired));
    assert!(fs::read(&record).unwrap() == before);
    server.verify().await;
    server.reset().await;
    fs::write(home.join("first.json"), before).unwrap();
    let second = issue(&server, &home, &exe, 2).await;
    assert!(first.login_owner_id != second.login_owner_id);
    manager.reload().await;
    assert!(manager.auth_cached().unwrap().get_token_data().unwrap() == second);
    assert!(fs::metadata(log).unwrap().len() == 0);
}
