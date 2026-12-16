"""Qualify curated, opt-in Codex index commands in a disposable full Windows package."""
import base64
from contextlib import closing, contextmanager
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import sqlite3
import subprocess
import tempfile
import uuid

HERE = Path(__file__).resolve()
PATCH = {"run-ai.ps1":["475b2d200013264b39e29ec89664da3cf5312e3d","77u/IyBPbmUgaW52b2NhdGlvbiBzZWxlY3RzIGV4YWN0bHkgb25lIGFkYXB0ZXIuIE5vIHByb3ZpZGVyIHN0YXRlIG9yIGxvY2sgaGVyZS4KJGVudjpQU01vZHVsZVBhdGggPSBbSU8uUGF0aF06OkNvbWJpbmUoJFBTSE9NRSwgJ01vZHVsZXMnKQokRXJyb3JBY3Rpb25QcmVmZXJlbmNlID0gJ1N0b3AnCiRmb3J3YXJkID0gQCgkYXJncykKJHBpY2tlciA9ICgkZm9yd2FyZC5Db3VudCAtZXEgMCkKJHByb3ZpZGVyID0gJ2NvZGV4JwppZiAoJHBpY2tlcikgewogICAgZG8gewogICAgICAgIFdyaXRlLUhvc3QgImBuPT09PT09PT09PSBBSSBQb3J0YWJsZSA9PT09PT09PT09IgogICAgICAgIFdyaXRlLUhvc3QgJ1sxXSBPcGVuQUkgQ29kZXgnCiAgICAgICAgV3JpdGUtSG9zdCAnWzJdIEdvb2dsZSBBbnRpZ3Jhdml0eScKICAgICAgICBXcml0ZS1Ib3N0ICdbR10gR29vZ2xlIOiuvue9ruS4juWOhuWPsuS8muivnScKICAgICAgICBXcml0ZS1Ib3N0ICdbMF0g6YCA5Ye6JwogICAgICAgICRhbnN3ZXIgPSBSZWFkLUhvc3QgJ+ivt+mAieaLqScKICAgICAgICBpZiAoJG51bGwgLWVxICRhbnN3ZXIpIHsgZXhpdCAwIH0KICAgICAgICAjIEFjY2VwdCB0aGUgQ2hpbmVzZSBJTUUncyBmdWxsLXdpZHRoIHZlcnNpb25zIG9mIHRoZXNlIHBpY2tlciBrZXlzIG9ubHkuCiAgICAgICAgJGFuc3dlciA9ICRhbnN3ZXIuVHJpbSgpLlJlcGxhY2UoJ++8kCcsJzAnKS5SZXBsYWNlKCfvvJEnLCcxJykuUmVwbGFjZSgn77ySJywnMicpLlJlcGxhY2UoJ++8pycsJ0cnKS5SZXBsYWNlKCfvvYcnLCdnJykKICAgICAgICBpZiAoJGFuc3dlciAtZXEgJzAnKSB7IGV4aXQgMCB9CiAgICB9IHVudGlsICgkYW5zd2VyIC1pbiBAKCcxJywnMicsJ0cnKSkKICAgIGlmICgkYW5zd2VyIC1pbiBAKCcyJywnRycpKSB7ICRwcm92aWRlciA9ICdhbnRpZ3Jhdml0eScgfQogICAgaWYgKCRhbnN3ZXIgLWVxICdHJykgeyAkZm9yd2FyZCA9IEAoJy0tYW50aWdyYXZpdHktbWVudScpIH0KfSBlbHNlaWYgKCRmb3J3YXJkWzBdIC1pbiBAKCctLWNvZGV4JywnLS1hbnRpZ3Jhdml0eScpKSB7CiAgICAkcHJvdmlkZXIgPSAkZm9yd2FyZFswXS5TdWJzdHJpbmcoMikuVG9Mb3dlckludmFyaWFudCgpCiAgICAkZm9yd2FyZCA9IEAoJGZvcndhcmQgfCBTZWxlY3QtT2JqZWN0IC1Ta2lwIDEpCn0KCmlmICghJHBpY2tlciAtYW5kICRwcm92aWRlciAtZXEgJ2NvZGV4JyAtYW5kICRmb3J3YXJkLkNvdW50IC1nZSAxIC1hbmQgJGZvcndhcmRbMF0gLWNlcSAnLS1yZXBhaXItbW92ZWQtc2Vzc2lvbicpIHsKICAgICRpZCA9IFtHdWlkXTo6RW1wdHkKICAgIGlmICgkZm9yd2FyZC5Db3VudCAtbmUgMyAtb3IgJGZvcndhcmRbMV0gLWNub3RpbiBAKCdwcmV2aWV3JywnYXBwbHknLCd1bmRvJykgLW9yCiAgICAgICAgLW5vdCBbR3VpZF06OlRyeVBhcnNlRXhhY3QoJGZvcndhcmRbMl0sICdEJywgW3JlZl0kaWQpKSB7CiAgICAgICAgV3JpdGUtSG9zdCAn55So5rOV77ya5ZCv5YqoQUkuYmF0IC0tY29kZXggLS1yZXBhaXItbW92ZWQtc2Vzc2lvbiBwcmV2aWV3fGFwcGx5fHVuZG8gPElEPicgLUZvcmVncm91bmRDb2xvciBZZWxsb3cKICAgICAgICBleGl0IDIKICAgIH0KICAgICRyZXBhaXIgPSBKb2luLVBhdGggJFBTU2NyaXB0Um9vdCAndG9vbC9jb2RleC1yZXBhaXItcmVzdW1lLnB5JwogICAgJHB5dGhvbiA9IEpvaW4tUGF0aCAkUFNTY3JpcHRSb290ICd0b29sL3B5dGhvbi9weXRob24uZXhlJwogICAgZm9yZWFjaCAoJGVudHJ5IGluIEAoJHJlcGFpciwgJHB5dGhvbikpIHsKICAgICAgICAkbGVhZiA9IEdldC1JdGVtIC1MaXRlcmFsUGF0aCAkZW50cnkgLUZvcmNlCiAgICAgICAgaWYgKCRsZWFmLlBTSXNDb250YWluZXIgLW9yICRsZWFmLkxpbmtUeXBlIC1vciAoW3N0cmluZ10kbGVhZi5Nb2RlKS5Db250YWlucygnbCcpKSB7CiAgICAgICAgICAgIHRocm93ICdVbnNhZmUgcGFja2FnZSByZXBhaXIgZW50cnkuJwogICAgICAgIH0KICAgICAgICBmb3IgKCRjaGVjayA9ICRlbnRyeTsgJGNoZWNrOyAkY2hlY2sgPSBbSU8uUGF0aF06OkdldERpcmVjdG9yeU5hbWUoJGNoZWNrKSkgewogICAgICAgICAgICAkbm9kZSA9IEdldC1JdGVtIC1MaXRlcmFsUGF0aCAkY2hlY2sgLUZvcmNlCiAgICAgICAgICAgIGlmICgoJG5vZGUuQXR0cmlidXRlcyAtYmFuZCBbSU8uRmlsZUF0dHJpYnV0ZXNdOjpSZXBhcnNlUG9pbnQpIC1uZSAwKSB7IHRocm93ICdVbnNhZmUgcmVwYWlyIGJvb3RzdHJhcCBwYXRoLicgfQogICAgICAgIH0KICAgIH0KICAgIGlmICgoR2V0LUZpbGVIYXNoIC1MaXRlcmFsUGF0aCAkcmVwYWlyIC1BbGdvcml0aG0gU0hBMjU2KS5IYXNoLlRvTG93ZXJJbnZhcmlhbnQoKSAtY25lICdjODE4YmM5NjBkMmJjMzFmMTUyZWI2ZTVlZDZkNjg2NGIyYjIwM2FkNTU0Zjc2NjdiMDU1MzFjYjk1ZmFhOGE4JykgewogICAgICAgIHRocm93ICdQb3J0YWJsZSBpbmRleCByZXBhaXIgZmFpbGVkIGl0cyBzb3VyY2UgZGlnZXN0IGNoZWNrLicKICAgIH0KICAgICYgJHB5dGhvbiAtSSAtQiAtUyAtWCB1dGY4ICRyZXBhaXIgJGZvcndhcmRbMV0gKCRpZC5Ub1N0cmluZygnRCcpKQogICAgZXhpdCAkTEFTVEVYSVRDT0RFCn0KJGFkYXB0ZXIgPSBKb2luLVBhdGggJFBTU2NyaXB0Um9vdCAicnVuLSRwcm92aWRlci5wczEiCiRpdGVtID0gR2V0LUl0ZW0gLUxpdGVyYWxQYXRoICRhZGFwdGVyIC1Gb3JjZQppZiAoJGl0ZW0uUFNJc0NvbnRhaW5lciAtb3IgJGl0ZW0uTGlua1R5cGUgLW9yICgkaXRlbS5BdHRyaWJ1dGVzIC1iYW5kIFtJTy5GaWxlQXR0cmlidXRlc106OlJlcGFyc2VQb2ludCkgLW9yCiAgICAoW3N0cmluZ10kaXRlbS5Nb2RlKS5Db250YWlucygnbCcpKSB7IHRocm93ICdVbnNhZmUgQUkgYWRhcHRlci4nIH0KJGdsb2JhbDpMQVNURVhJVENPREUgPSAwCiYgJGFkYXB0ZXIgQGZvcndhcmQKIyBDdHJsK0Mgb3IgYW4gZXhwbGljaXQgcHJvdmlkZXIgY2FuY2VsbGF0aW9uIGlzIEJhY2sgaW4gdGhlIG1lbnUsIG5vdCBhIGZhaWx1cmUuCiMgRXhwbGljaXQgQ0xJIGludm9jYXRpb25zIHN0aWxsIHJldHVybiB0aGUgcmVhbCBjYW5jZWxsYXRpb24gc3RhdHVzIHRvIHNjcmlwdHMuCmlmICgkcGlja2VyIC1hbmQgJExBU1RFWElUQ09ERSAtZXEgMTMwKSB7IGV4aXQgODAgfQojIEEgYnVzeSBHb29nbGUgd2luZG93IGlzIG5vdCBhIGZhaWxlZCBzdGFydHVwOyB0aGUgc2FtZSBwaWNrZXIgY2FuIG9wZW4gQ29kZXguCmlmICgkcGlja2VyIC1hbmQgJHByb3ZpZGVyIC1lcSAnYW50aWdyYXZpdHknIC1hbmQgJExBU1RFWElUQ09ERSAtZXEgODEpIHsgZXhpdCA4MCB9CiRnb29nbGVNZW51ID0gJHByb3ZpZGVyIC1lcSAnYW50aWdyYXZpdHknIC1hbmQgJGZvcndhcmQuQ291bnQgLWVxIDEgLWFuZCAkZm9yd2FyZFswXSAtY2VxICctLWFudGlncmF2aXR5LW1lbnUnCmlmICgkTEFTVEVYSVRDT0RFIC1lcSA4MCAtYW5kICEkcGlja2VyIC1hbmQgKCEkZm9yd2FyZC5Db3VudCAtb3IgJGdvb2dsZU1lbnUpKSB7IGV4aXQgMCB9CmV4aXQgJExBU1RFWElUQ09ERQo="],"tool/codex-repair-resume.py":["1ab861d21f1fab1889a6e72401f837189f6bd0d6","IiIiRXhwbGljaXQsIHNpbmdsZS1jb252ZXJzYXRpb24gaW5kZXggcmVjb3ZlcnkgZm9yIHRoaXMgV2luZG93cyBwb3J0YWJsZSBwYWNrYWdlLiIiIgppbXBvcnQgYXJncGFyc2UKZnJvbSBjb250ZXh0bGliIGltcG9ydCBjbG9zaW5nLCBjb250ZXh0bWFuYWdlcgppbXBvcnQgY3R5cGVzCmZyb20gY3R5cGVzIGltcG9ydCB3aW50eXBlcwppbXBvcnQgaGFzaGxpYgppbXBvcnQganNvbgppbXBvcnQgbXN2Y3J0CmltcG9ydCBvcwpmcm9tIHBhdGhsaWIgaW1wb3J0IFBhdGgsIFB1cmVXaW5kb3dzUGF0aAppbXBvcnQgcmUKaW1wb3J0IHNodXRpbAppbXBvcnQgc3FsaXRlMwppbXBvcnQgc3RhdAppbXBvcnQgc3lzCmltcG9ydCB1dWlkCgoKUk9PVCA9IFBhdGgob3MucGF0aC5hYnNwYXRoKF9fZmlsZV9fKSkucGFyZW50c1sxXQpTUUxJVEUgPSBST09UIC8gInNxbGl0ZSIKQkFDS1VQUyA9IFNRTElURSAvICJyZXN1bWUtcmVwYWlyLWJhY2t1cHMiCkxJTUlUID0gMjQgKiAxMDI0ICogMTAyNAoKCmNsYXNzIFJlZnVzZWQoRXhjZXB0aW9uKToKICAgIHBhc3MKCgpkZWYgcmVxdWlyZShvaywgcmVhc29uKToKICAgIGlmIG5vdCBvazoKICAgICAgICByYWlzZSBSZWZ1c2VkKHJlYXNvbikKCgpkZWYgb3JkaW5hcnkocGF0aCwgZm9sZGVyPUZhbHNlLCBtaXNzaW5nPUZhbHNlKToKICAgIHBhdGggPSBQYXRoKHBhdGgpCiAgICByZXF1aXJlKHBhdGggPT0gUk9PVCBvciBwYXRoLmlzX3JlbGF0aXZlX3RvKFJPT1QpLCAi6Lev5b6E5LiN5piv5q2k5L6/5pC655uu5b2V55qE5oiQ5ZGY44CCIikKICAgIGZvciBpdGVtIGluICgqcmV2ZXJzZWQocGF0aC5wYXJlbnRzKSwgcGF0aCk6CiAgICAgICAgdHJ5OgogICAgICAgICAgICBpbmZvID0gaXRlbS5sc3RhdCgpCiAgICAgICAgZXhjZXB0IEZpbGVOb3RGb3VuZEVycm9yOgogICAgICAgICAgICBpZiBtaXNzaW5nIGFuZCBpdGVtID09IHBhdGg6CiAgICAgICAgICAgICAgICByZXR1cm4gRmFsc2UKICAgICAgICAgICAgcmFpc2UgUmVmdXNlZCgi5L+u5aSN5omA6ZyA55uu5b2V5oiW5paH5Lu25LiN5a2Y5Zyo44CCIikgZnJvbSBOb25lCiAgICAgICAgcmVxdWlyZShub3QgaW5mby5zdF9maWxlX2F0dHJpYnV0ZXMgJiBzdGF0LkZJTEVfQVRUUklCVVRFX1JFUEFSU0VfUE9JTlQsCiAgICAgICAgICAgICAgICAi5LiN5pSv5oyB6IGU5o6l5oiW56ym5Y+36ZO+5o6l5LiK55qE57Si5byV5L+u5aSN44CCIikKICAgICAgICBpZiBpdGVtICE9IHBhdGggb3IgZm9sZGVyOgogICAgICAgICAgICByZXF1aXJlKHN0YXQuU19JU0RJUihpbmZvLnN0X21vZGUpLCAi5L+u5aSN5omA6ZyA6Lev5b6E5LiN5piv5pmu6YCa55uu5b2V44CCIikKICAgICAgICBlbHNlOgogICAgICAgICAgICByZXF1aXJlKHN0YXQuU19JU1JFRyhpbmZvLnN0X21vZGUpIGFuZCBpbmZvLnN0X25saW5rID09IDEsICLkv67lpI3miYDpnIDmlofku7bkuI3mmK/mma7pgJrljZXpk77mjqXmlofku7bjgIIiKQogICAgcmV0dXJuIFRydWUKCgpAY29udGV4dG1hbmFnZXIKZGVmIG93bl9oYW5kbGUocGF0aCwgYWNjZXNzLCBtb2RlLCAqLCBzaGFyZT0wKToKICAgIGtlcm5lbCA9IGN0eXBlcy5XaW5ETEwoImtlcm5lbDMyIiwgdXNlX2xhc3RfZXJyb3I9VHJ1ZSkKICAgIGtlcm5lbC5DcmVhdGVGaWxlVy5hcmd0eXBlcyA9ICh3aW50eXBlcy5MUENXU1RSLCB3aW50eXBlcy5EV09SRCwgd2ludHlwZXMuRFdPUkQsIGN0eXBlcy5jX3ZvaWRfcCwKICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICB3aW50eXBlcy5EV09SRCwgd2ludHlwZXMuRFdPUkQsIHdpbnR5cGVzLkhBTkRMRSkKICAgIGtlcm5lbC5DcmVhdGVGaWxlVy5yZXN0eXBlID0gd2ludHlwZXMuSEFORExFCiAgICBrZXJuZWwuQ2xvc2VIYW5kbGUuYXJndHlwZXMgPSAod2ludHlwZXMuSEFORExFLCkKICAgIHJlcXVpcmUobm90IHBhdGguaXNfc3ltbGluaygpLCAi6ZSB6Lev5b6E5LiN5piv5pmu6YCa5paH5Lu244CCIikKICAgIGhhbmRsZSA9IGtlcm5lbC5DcmVhdGVGaWxlVyhzdHIocGF0aCksIGFjY2Vzcywgc2hhcmUsIE5vbmUsIG1vZGUsIDB4ODAsIE5vbmUpCiAgICByZXF1aXJlKGhhbmRsZSBub3QgaW4gKE5vbmUsIGN0eXBlcy5jX3ZvaWRfcCgtMSkudmFsdWUpLAogICAgICAgICAgICAi57Si5byV5oiW5L6/5pC65YyF5q2j5Zyo5L2/55So77yM6K+36YCA5Ye6IENvZGV4IOWGjeivleOAgiIpCiAgICB0cnk6CiAgICAgICAgeWllbGQgaGFuZGxlCiAgICBmaW5hbGx5OgogICAgICAgIGlmIGhhbmRsZSBpcyBub3QgTm9uZToKICAgICAgICAgICAga2VybmVsLkNsb3NlSGFuZGxlKGhhbmRsZSkKCgpAY29udGV4dG1hbmFnZXIKZGVmIGxvY2tlZF9saXZlKGxpdmUpOgogICAgIiIiUGVybWl0IGF0b21pYyByZXBsYWNlbWVudCB3aGlsZSBwcmV2ZW50aW5nIGFuIG9yZGluYXJ5IGNvbmN1cnJlbnQgd3JpdGVyLiIiIgogICAga2VybmVsID0gY3R5cGVzLldpbkRMTCgia2VybmVsMzIiLCB1c2VfbGFzdF9lcnJvcj1UcnVlKQogICAga2VybmVsLkNyZWF0ZUZpbGVXLmFyZ3R5cGVzID0gKHdpbnR5cGVzLkxQQ1dTVFIsIHdpbnR5cGVzLkRXT1JELCB3aW50eXBlcy5EV09SRCwgY3R5cGVzLmNfdm9pZF9wLAogICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgIHdpbnR5cGVzLkRXT1JELCB3aW50eXBlcy5EV09SRCwgd2ludHlwZXMuSEFORExFKQogICAga2VybmVsLkNyZWF0ZUZpbGVXLnJlc3R5cGUgPSB3aW50eXBlcy5IQU5ETEUKICAgIGtlcm5lbC5DbG9zZUhhbmRsZS5hcmd0eXBlcyA9ICh3aW50eXBlcy5IQU5ETEUsKQogICAgb3JkaW5hcnkobGl2ZSkKICAgIGhhbmRsZSA9IGtlcm5lbC5DcmVhdGVGaWxlVyhzdHIobGl2ZSksIDB4ODAwMDAwMDAsIDQsIE5vbmUsIDMsIDB4ODAsIE5vbmUpCiAgICByZXF1aXJlKGhhbmRsZSBub3QgaW4gKE5vbmUsIGN0eXBlcy5jX3ZvaWRfcCgtMSkudmFsdWUpLCAi5peg5rOV5Y2V54us6ZSB5a6a5b2T5YmN57Si5byV77yM5bey5YGc5q2i44CCIikKICAgIHRyeToKICAgICAgICBmZCA9IG1zdmNydC5vcGVuX29zZmhhbmRsZShoYW5kbGUsIG9zLk9fUkRPTkxZIHwgb3MuT19CSU5BUlkpCiAgICBleGNlcHQgT1NFcnJvcjoKICAgICAgICBrZXJuZWwuQ2xvc2VIYW5kbGUoaGFuZGxlKQogICAgICAgIHJhaXNlCiAgICB3aXRoIG9zLmZkb3BlbihmZCwgInJiIikgYXMgYm9keToKICAgICAgICB5aWVsZCBib2R5CgoKZGVmIHV1aWRfdGV4dCh2YWx1ZSk6CiAgICByZXF1aXJlKGlzaW5zdGFuY2UodmFsdWUsIHN0cikgYW5kIHJlLmZ1bGxtYXRjaChyIlswLTlhLWZBLUZdezh9KD86LVswLTlhLWZBLUZdezR9KXszfS1bMC05YS1mQS1GXXsxMn0iLCB2YWx1ZSksCiAgICAgICAgICAgICLor7fovpPlhaXlrozmlbTnmoTkvJror53miJbkv67lpI0gSUTjgIIiKQogICAgcmV0dXJuIHN0cih1dWlkLlVVSUQodmFsdWUpKQoKCmRlZiBub19zaWRlY2FycyhsaXZlKToKICAgIGZvciBzdWZmaXggaW4gKCItd2FsIiwgIi1zaG0iLCAiLWpvdXJuYWwiKToKICAgICAgICByZXF1aXJlKG5vdCBvcmRpbmFyeShsaXZlLndpdGhfbmFtZShsaXZlLm5hbWUgKyBzdWZmaXgpLCBtaXNzaW5nPVRydWUpLAogICAgICAgICAgICAgICAgIue0ouW8leS7jeacieaXpeW/l+aWh+S7tu+8m+ivt+W9u+W6lemAgOWHuiBDb2RleCDlkI7ph43or5XjgILmsqHmnInmuIXpmaTku7vkvZXmlbDmja7lupPmlofku7bjgIIiKQoKCmRlZiBzdGF0ZV9maWxlKCk6CiAgICBvcmRpbmFyeShTUUxJVEUsIGZvbGRlcj1UcnVlKQogICAgZmlsZXMgPSBbaXRlbSBmb3IgaXRlbSBpbiBTUUxJVEUuZ2xvYigic3RhdGVfKi5zcWxpdGUiKQogICAgICAgICAgICAgaWYgcmUuZnVsbG1hdGNoKHIic3RhdGVfWzAtOV0rXC5zcWxpdGUiLCBpdGVtLm5hbWUpXQogICAgcmVxdWlyZShsZW4oZmlsZXMpID09IDEsICLml6Dms5XllK/kuIDnoa7lrprkvr/mkLogQ29kZXgg55qEIHN0YXRlIOe0ouW8le+8m+acquS/ruaUueaWh+S7tuOAgiIpCiAgICBsaXZlID0gZmlsZXNbMF0KICAgIG9yZGluYXJ5KGxpdmUpCiAgICByZXF1aXJlKDAgPCBsaXZlLnN0YXQoKS5zdF9zaXplIDw9IExJTUlULCAi57Si5byV5Li656m65oiW6LaF6L+H5q2k5oGi5aSN5pa55byP55qE5a6J5YWo6ZmQ6aKd44CCIikKICAgIG5vX3NpZGVjYXJzKGxpdmUpCiAgICByZXR1cm4gbGl2ZQoKCmRlZiBybyhwYXRoKToKICAgIG9yZGluYXJ5KHBhdGgpCiAgICByZXR1cm4gc3FsaXRlMy5jb25uZWN0KHBhdGguYXNfdXJpKCkgKyAiP21vZGU9cm8maW1tdXRhYmxlPTEiLCB1cmk9VHJ1ZSwgdGltZW91dD00KQoKCmRlZiBzaGEocGF0aCk6CiAgICBvcmRpbmFyeShwYXRoKQogICAgd2l0aCBwYXRoLm9wZW4oInJiIikgYXMgYm9keToKICAgICAgICByZXR1cm4gaGFzaGxpYi5maWxlX2RpZ2VzdChib2R5LCAic2hhMjU2IikuaGV4ZGlnZXN0KCkKCgpkZWYgZGlnZXN0X29rKHZhbHVlKToKICAgIHJldHVybiBpc2luc3RhbmNlKHZhbHVlLCBzdHIpIGFuZCByZS5mdWxsbWF0Y2gociJbYS1mMC05XXs2NH0iLCB2YWx1ZSkgaXMgbm90IE5vbmUKCgpkZWYgY29weV9mc3luY2VkKHNvdXJjZSwgdGFyZ2V0KToKICAgIG9yZGluYXJ5KHNvdXJjZSkKICAgIHJlcXVpcmUobm90IG9yZGluYXJ5KHRhcmdldCwgbWlzc2luZz1UcnVlKSwgIuaBouWkjeebruagh+W3sue7j+WtmOWcqOOAgiIpCiAgICB3aXRoIHNvdXJjZS5vcGVuKCJyYiIpIGFzIGlucCwgdGFyZ2V0Lm9wZW4oInhiIikgYXMgb3V0OgogICAgICAgIHNodXRpbC5jb3B5ZmlsZW9iaihpbnAsIG91dCkKICAgICAgICBvdXQuZmx1c2goKQogICAgICAgIG9zLmZzeW5jKG91dC5maWxlbm8oKSkKCgpkZWYgc25hcHNob3RzKGRiKToKICAgIHNjaGVtYSA9IHR1cGxlKGRiLmV4ZWN1dGUoIlNFTEVDVCB0eXBlLG5hbWUsdGJsX25hbWUsc3FsIEZST00gc3FsaXRlX3NjaGVtYSBPUkRFUiBCWSB0eXBlLG5hbWUiKSkKICAgIHJvd3MgPSB7fQogICAgZm9yIGtpbmQsIG5hbWUsIF8sIF8gaW4gc2NoZW1hOgogICAgICAgIGlmIGtpbmQgPT0gInRhYmxlIjoKICAgICAgICAgICAgaWRlbnRpZmllciA9ICciJyArIG5hbWUucmVwbGFjZSgnIicsICciIicpICsgJyInCiAgICAgICAgICAgIHJvd3NbbmFtZV0gPSBzb3J0ZWQoZGIuZXhlY3V0ZSgiU0VMRUNUICogRlJPTSAiICsgaWRlbnRpZmllcikuZmV0Y2hhbGwoKSwga2V5PXJlcHIpCiAgICBwcmFnbWFzID0gdHVwbGUoZGIuZXhlY3V0ZSgiUFJBR01BIHVzZXJfdmVyc2lvbiIpKSArIHR1cGxlKGRiLmV4ZWN1dGUoIlBSQUdNQSBhcHBsaWNhdGlvbl9pZCIpKQogICAgcmV0dXJuIChzY2hlbWEsIHByYWdtYXMpLCByb3dzCgoKZGVmIHNwbGl0X2luZGV4KG9yaWdpbmFsLCBzZXNzaW9uKToKICAgIGRiID0gcm8ob3JpZ2luYWwpCiAgICB0cnk6CiAgICAgICAgY29scyA9IHtuYW1lOiBpIGZvciBpLCBuYW1lLCAqXyBpbiBkYi5leGVjdXRlKCJQUkFHTUEgdGFibGVfaW5mbyh0aHJlYWRzKSIpfQogICAgICAgIHJlcXVpcmUoeyJpZCIsICJyb2xsb3V0X3BhdGgiLCAibmFtZSIsICJpc19waW5uZWQiLCAiY3dkIn0gPD0gY29scy5rZXlzKCksCiAgICAgICAgICAgICAgICAi57Si5byV57uT5p6E5LiN5piv5bey6aqM6K+B55qEIENvZGV4IOagvOW8j+OAgiIpCiAgICAgICAgcm93ID0gZGIuZXhlY3V0ZSgiU0VMRUNUIHJvbGxvdXRfcGF0aCBGUk9NIHRocmVhZHMgV0hFUkUgaWQ9PyIsIChzZXNzaW9uLCkpLmZldGNob25lKCkKICAgIGZpbmFsbHk6CiAgICAgICAgZGIuY2xvc2UoKQogICAgcmVxdWlyZShyb3cgYW5kIGlzaW5zdGFuY2Uocm93WzBdLCBzdHIpLCAi57Si5byV5Lit5rKh5pyJ6K+l5Lya6K+d44CCIikKICAgIGZvcm1lciA9IFB1cmVXaW5kb3dzUGF0aChyb3dbMF0ucmVtb3ZlcHJlZml4KCJcXFxcP1xcIikpCiAgICBwYXJ0cyA9IGZvcm1lci5wYXJ0cwogICAgcmVxdWlyZShmb3JtZXIuaXNfYWJzb2x1dGUoKSBhbmQgcmUuZnVsbG1hdGNoKHIiW0EtWmEtel06XFwiLCBmb3JtZXIuYW5jaG9yKQogICAgICAgICAgICBhbmQgbGVuKHBhcnRzKSA+PSA3IGFuZCB0dXBsZShwLmNhc2Vmb2xkKCkgZm9yIHAgaW4gcGFydHNbLTY6LTRdKSA9PSAoImhvbWUiLCAic2Vzc2lvbnMiKQogICAgICAgICAgICBhbmQgYWxsKHJlLmZ1bGxtYXRjaChyIlswLTldezR9IiBpZiBpID09IDAgZWxzZSByIlswLTldezJ9IiwgcCkKICAgICAgICAgICAgICAgICAgICBmb3IgaSwgcCBpbiBlbnVtZXJhdGUocGFydHNbLTQ6LTFdKSkKICAgICAgICAgICAgYW5kIHJlLmZ1bGxtYXRjaChyInJvbGxvdXQtWzAtOVQtXSstW2EtZkEtRjAtOS1dezM2fVwuanNvbmwiLCBwYXJ0c1stMV0pCiAgICAgICAgICAgIGFuZCBwYXJ0c1stMV0ubG93ZXIoKS5lbmRzd2l0aChzZXNzaW9uICsgIi5qc29ubCIpLCAi5pyq5om+5Yiw5Y+v5ZSv5LiA5a+55bqU55qE5YyF5YaF5Lya6K+d6K6w5b2V44CCIikKICAgIHRhcmdldCA9IFJPT1Quam9pbnBhdGgoKnBhcnRzWy02Ol0pCiAgICBvcmRpbmFyeSh0YXJnZXQpCiAgICByZXF1aXJlKGZvcm1lciAhPSBQdXJlV2luZG93c1BhdGgodGFyZ2V0KSwgIue0ouW8leW3sue7j+aMh+WQkeW9k+WJjeebruW9le+8jOS4jemcgOimgeS/ruWkjeOAgiIpCiAgICB3aXRoIHRhcmdldC5vcGVuKCJyYiIpIGFzIGxvZzoKICAgICAgICBmaXJzdCA9IGxvZy5yZWFkbGluZSgyNjIxNDUpCiAgICByZXF1aXJlKDEgPD0gbGVuKGZpcnN0KSA8PSAyNjIxNDQgYW5kIGZpcnN0LmVuZHN3aXRoKGIiXG4iKSwgIuS8muivneWFg+aVsOaNruS4jeiDveWuieWFqOehruiupOOAgiIpCiAgICBtZXRhID0ganNvbi5sb2FkcyhmaXJzdCkKICAgIHJlcXVpcmUoaXNpbnN0YW5jZShtZXRhLCBkaWN0KSBhbmQgbWV0YS5nZXQoInR5cGUiKSA9PSAic2Vzc2lvbl9tZXRhIgogICAgICAgICAgICBhbmQgaXNpbnN0YW5jZShtZXRhLmdldCgicGF5bG9hZCIpLCBkaWN0KSBhbmQgbWV0YVsicGF5bG9hZCJdLmdldCgiaWQiKSA9PSBzZXNzaW9uLAogICAgICAgICAgICAi5Lya6K+d6K6w5b2VIElEIOS4jeWMuemFjeOAgiIpCiAgICByZXR1cm4gcm93WzBdLCB0YXJnZXQsIGNvbHMKCgpkZWYgY29waWVkX2RpZmYob3JpZ2luYWwsIHJlcGFpcmVkLCBzZXNzaW9uLCBmb3JtZXIsIHRhcmdldCwgY29scyk6CiAgICB3aXRoIGNsb3Npbmcocm8ob3JpZ2luYWwpKSBhcyBzcmMsIGNsb3Npbmcocm8ocmVwYWlyZWQpKSBhcyBkc3Q6CiAgICAgICAgYmVmb3JlLCByb3dzID0gc25hcHNob3RzKHNyYykKICAgICAgICBhZnRlciwgY2hhbmdlZCA9IHNuYXBzaG90cyhkc3QpCiAgICAgICAgc2VsZWN0ZWQgPSBbcm93IGZvciByb3cgaW4gcm93c1sidGhyZWFkcyJdIGlmIHJvd1tjb2xzWyJpZCJdXSA9PSBzZXNzaW9uXQogICAgICAgIHJlcXVpcmUobGVuKHNlbGVjdGVkKSA9PSAxIGFuZCBzZWxlY3RlZFswXVtjb2xzWyJyb2xsb3V0X3BhdGgiXV0gPT0gZm9ybWVyLCAi5Y6f5aeL57Si5byV5LiN5Yy56YWN44CCIikKICAgICAgICByZXBsYWNlbWVudCA9IGxpc3Qoc2VsZWN0ZWRbMF0pCiAgICAgICAgcmVwbGFjZW1lbnRbY29sc1sicm9sbG91dF9wYXRoIl1dID0gc3RyKHRhcmdldCkKICAgICAgICBjb3JyZWN0X3Jvd3MgPSBzb3J0ZWQoW3JvdyBmb3Igcm93IGluIHJvd3NbInRocmVhZHMiXSBpZiByb3dbY29sc1siaWQiXV0gIT0gc2Vzc2lvbl0gKwogICAgICAgICAgICAgICAgICAgICAgICAgICAgICBbdHVwbGUocmVwbGFjZW1lbnQpXSwga2V5PXJlcHIpCiAgICAgICAgcmVxdWlyZShiZWZvcmUgPT0gYWZ0ZXIgYW5kIGNoYW5nZWQgPT0geyoqcm93cywgInRocmVhZHMiOiBjb3JyZWN0X3Jvd3N9IGFuZAogICAgICAgICAgICAgICAgZHN0LmV4ZWN1dGUoIlBSQUdNQSBxdWlja19jaGVjayIpLmZldGNob25lKCkgPT0gKCJvayIsKSwgIuS/ruWkjeWJr+acrOWMheWQq+mineWkluWPmOWMlu+8jOacquWQr+eUqOOAgiIpCgoKZGVmIG1ha2VfY29weShvcmlnaW5hbCwgcmVwYWlyZWQsIHNlc3Npb24sIGZvcm1lciwgdGFyZ2V0KToKICAgIHJlcXVpcmUobm90IG9yZGluYXJ5KHJlcGFpcmVkLCBtaXNzaW5nPVRydWUpLCAi5L+u5aSN5Ymv5pys5bey57uP5a2Y5Zyo44CCIikKICAgIHdpdGggY2xvc2luZyhybyhvcmlnaW5hbCkpIGFzIHNyYywgY2xvc2luZyhzcWxpdGUzLmNvbm5lY3QocmVwYWlyZWQsIHRpbWVvdXQ9NCkpIGFzIGRzdDoKICAgICAgICBzcmMuYmFja3VwKGRzdCkKCiAgICAgICAgZGVmIHdyaXRlX3BvbGljeShhY3Rpb24sIHRhYmxlLCBjb2x1bW4sIGRiLCBvcmlnaW4pOgogICAgICAgICAgICBpZiBhY3Rpb24gaW4gKHNxbGl0ZTMuU1FMSVRFX1JFQUQsIHNxbGl0ZTMuU1FMSVRFX1NFTEVDVCwgc3FsaXRlMy5TUUxJVEVfVFJBTlNBQ1RJT04pIGFuZCBub3Qgb3JpZ2luOgogICAgICAgICAgICAgICAgcmV0dXJuIHNxbGl0ZTMuU1FMSVRFX09LCiAgICAgICAgICAgIGlmIChhY3Rpb24sIHRhYmxlLCBjb2x1bW4sIGRiLCBvcmlnaW4pID09IChzcWxpdGUzLlNRTElURV9VUERBVEUsICJ0aHJlYWRzIiwgInJvbGxvdXRfcGF0aCIsICJtYWluIiwgTm9uZSk6CiAgICAgICAgICAgICAgICByZXR1cm4gc3FsaXRlMy5TUUxJVEVfT0sKICAgICAgICAgICAgcmV0dXJuIHNxbGl0ZTMuU1FMSVRFX0RFTlkKCiAgICAgICAgZHN0LnNldF9hdXRob3JpemVyKHdyaXRlX3BvbGljeSkKICAgICAgICB0cnk6CiAgICAgICAgICAgIGNvdW50ID0gZHN0LmV4ZWN1dGUoIlVQREFURSB0aHJlYWRzIFNFVCByb2xsb3V0X3BhdGg9PyBXSEVSRSBpZD0/IEFORCByb2xsb3V0X3BhdGg9PyIsCiAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgKHN0cih0YXJnZXQpLCBzZXNzaW9uLCBmb3JtZXIpKS5yb3djb3VudAogICAgICAgICAgICByZXF1aXJlKGNvdW50ID09IDEsICLmnKrog73pmZDlrprkuLrkv67mlLnkuIDnrJTkvJror53ntKLlvJXjgIIiKQogICAgICAgICAgICBkc3QuY29tbWl0KCkKICAgICAgICBmaW5hbGx5OgogICAgICAgICAgICBkc3Quc2V0X2F1dGhvcml6ZXIoTm9uZSkKICAgICAgICByZXF1aXJlKGRzdC5leGVjdXRlKCJQUkFHTUEgam91cm5hbF9tb2RlPURFTEVURSIpLmZldGNob25lKCkgPT0gKCJkZWxldGUiLCksICLlia/mnKzml6Dms5XlronlhajlsIHlrZjjgIIiKQogICAgbm9fc2lkZWNhcnMocmVwYWlyZWQpCgoKZGVmIHByZXZpZXcobGl2ZSwgc2Vzc2lvbik6CiAgICBpZiBub3Qgb3JkaW5hcnkoQkFDS1VQUywgZm9sZGVyPVRydWUsIG1pc3Npbmc9VHJ1ZSk6CiAgICAgICAgQkFDS1VQUy5ta2RpcigpCiAgICBwbGFuX2lkID0gc3RyKHV1aWQudXVpZDQoKSkKICAgIGFyZWEgPSBCQUNLVVBTIC8gcGxhbl9pZAogICAgcmVxdWlyZShub3Qgb3JkaW5hcnkoYXJlYSwgZm9sZGVyPVRydWUsIG1pc3Npbmc9VHJ1ZSksICLkv67lpI3nvJblj7flt7LlrZjlnKjjgIIiKQogICAgc2NyYXRjaCA9IEJBQ0tVUFMgLyAoIi4iICsgcGxhbl9pZCArICIucHJldmlldyIpCiAgICByZXF1aXJlKG5vdCBvcmRpbmFyeShzY3JhdGNoLCBmb2xkZXI9VHJ1ZSwgbWlzc2luZz1UcnVlKSwgIumihOiniOS9jee9ruW3suWtmOWcqOOAgiIpCiAgICBzY3JhdGNoLm1rZGlyKCkKICAgIHRyeToKICAgICAgICBvcmlnaW5hbCwgcmVwYWlyZWQgPSBzY3JhdGNoIC8gIm9yaWdpbmFsLnNxbGl0ZSIsIHNjcmF0Y2ggLyAicmVwYWlyZWQuc3FsaXRlIgogICAgICAgIHdpdGggbG9ja2VkX2xpdmUobGl2ZSkgYXMgYm9keToKICAgICAgICAgICAgbm9fc2lkZWNhcnMobGl2ZSkKICAgICAgICAgICAgd2l0aCBvcmlnaW5hbC5vcGVuKCJ4YiIpIGFzIG91dDoKICAgICAgICAgICAgICAgIHNodXRpbC5jb3B5ZmlsZW9iaihib2R5LCBvdXQpCiAgICAgICAgICAgICAgICBvdXQuZmx1c2goKQogICAgICAgICAgICAgICAgb3MuZnN5bmMob3V0LmZpbGVubygpKQogICAgICAgIGZvcm1lciwgdGFyZ2V0LCBjb2xzID0gc3BsaXRfaW5kZXgob3JpZ2luYWwsIHNlc3Npb24pCiAgICAgICAgbWFrZV9jb3B5KG9yaWdpbmFsLCByZXBhaXJlZCwgc2Vzc2lvbiwgZm9ybWVyLCB0YXJnZXQpCiAgICAgICAgY29waWVkX2RpZmYob3JpZ2luYWwsIHJlcGFpcmVkLCBzZXNzaW9uLCBmb3JtZXIsIHRhcmdldCwgY29scykKICAgICAgICBwbGFuID0geyJmb3JtYXQiOiAxLCAic2Vzc2lvbiI6IHNlc3Npb24sICJkYXRhYmFzZSI6IGxpdmUubmFtZSwKICAgICAgICAgICAgICAgICJvcmlnaW5hbF9zaGEyNTYiOiBzaGEob3JpZ2luYWwpLCAicmVwYWlyZWRfc2hhMjU2Ijogc2hhKHJlcGFpcmVkKX0KICAgICAgICB3aXRoIChzY3JhdGNoIC8gInBsYW4uanNvbiIpLm9wZW4oIngiLCBlbmNvZGluZz0idXRmLTgiKSBhcyBzdHJlYW06CiAgICAgICAgICAgIGpzb24uZHVtcChwbGFuLCBzdHJlYW0sIHNvcnRfa2V5cz1UcnVlLCBzZXBhcmF0b3JzPSgiLCIsICI6IikpCiAgICAgICAgICAgIHN0cmVhbS5mbHVzaCgpCiAgICAgICAgICAgIG9zLmZzeW5jKHN0cmVhbS5maWxlbm8oKSkKICAgICAgICBzY3JhdGNoLnJlbmFtZShhcmVhKQogICAgZmluYWxseToKICAgICAgICBpZiBzY3JhdGNoLmV4aXN0cygpOgogICAgICAgICAgICBzaHV0aWwucm10cmVlKHNjcmF0Y2gpCiAgICBwcmludChmIumihOiniOmAmui/h++8jOWPquS/ruWkjeS4gOeslOS8muivnee0ouW8leOAguW9k+WJjeaVsOaNruW6k+acquaUueWPmOOAguS/ruWkjSBJRO+8mntwbGFuX2lkfSIpCiAgICBwcmludChmIuimgeWQr+eUqO+8muWQr+WKqEFJLmJhdCAtLWNvZGV4IC0tcmVwYWlyLW1vdmVkLXNlc3Npb24gYXBwbHkge3BsYW5faWR9IikKCgpkZWYgYXRvbWljX2luc3RhbGwoc3RhZ2VkLCBsaXZlKToKICAgICIiIlVzZSBXaW5kb3dzJyBzdXBwb3J0ZWQgcmVwbGFjZS1ieS1oYW5kbGUgd2hpbGUgdGhlIG9sZCBmaWxlIGlzIGxvY2tlZC4iIiIKICAgIGNsYXNzIFJlbmFtZUluZm8oY3R5cGVzLlN0cnVjdHVyZSk6CiAgICAgICAgX2ZpZWxkc18gPSBbKCJmbGFncyIsIHdpbnR5cGVzLkRXT1JEKSwgKCJyb290Iiwgd2ludHlwZXMuSEFORExFKSwKICAgICAgICAgICAgICAgICAgICAoImxlbmd0aCIsIHdpbnR5cGVzLkRXT1JEKSwgKCJuYW1lIiwgd2ludHlwZXMuV0NIQVIgKiAxKV0KCiAgICBzcGVsbGluZyA9IHN0cihsaXZlKS5lbmNvZGUoInV0Zi0xNi1sZSIpCiAgICBvZmZzZXQgPSBSZW5hbWVJbmZvLm5hbWUub2Zmc2V0CiAgICBzaXplID0gbWF4KGN0eXBlcy5zaXplb2YoUmVuYW1lSW5mbyksIG9mZnNldCArIGxlbihzcGVsbGluZykgKyAyKQogICAgYnVmID0gY3R5cGVzLmNyZWF0ZV9zdHJpbmdfYnVmZmVyKHNpemUpCiAgICBoZWFkZXIgPSBSZW5hbWVJbmZvLmZyb21fYnVmZmVyKGJ1ZikKICAgICMgUkVQTEFDRV9JRl9FWElTVFMgYW5kIFBPU0lYX1NFTUFOVElDUzogb3VyIG93biByZWFkIGhhbmRsZSBwZXJtaXRzCiAgICAjIGRlbGV0aW9uIGJ1dCByZWplY3RzIGNvbXBldGluZyBvcmRpbmFyeSBEQiByZWFkZXJzL3dyaXRlcnMuIFRoZXJlIGlzCiAgICAjIGludGVudGlvbmFsbHkgbm8gdW5sb2NrZWQgb3IgZGVzdHJ1Y3RpdmUgZmFsbGJhY2sgb24gb2xkZXIgc3lzdGVtcy4KICAgIGhlYWRlci5mbGFncyA9IDMKICAgIGhlYWRlci5sZW5ndGggPSBsZW4oc3BlbGxpbmcpCiAgICBjdHlwZXMubWVtbW92ZShjdHlwZXMuYWRkcmVzc29mKGJ1ZikgKyBvZmZzZXQsIHNwZWxsaW5nLCBsZW4oc3BlbGxpbmcpKQogICAgZGxsID0gY3R5cGVzLldpbkRMTCgia2VybmVsMzIiLCB1c2VfbGFzdF9lcnJvcj1UcnVlKQogICAgZGxsLlNldEZpbGVJbmZvcm1hdGlvbkJ5SGFuZGxlLmFyZ3R5cGVzID0gKHdpbnR5cGVzLkhBTkRMRSwgY3R5cGVzLmNfaW50LCBjdHlwZXMuY192b2lkX3AsIHdpbnR5cGVzLkRXT1JEKQogICAgZGxsLlNldEZpbGVJbmZvcm1hdGlvbkJ5SGFuZGxlLnJlc3R5cGUgPSB3aW50eXBlcy5CT09MCiAgICBvcmRpbmFyeShzdGFnZWQpCiAgICB3aXRoIG93bl9oYW5kbGUoc3RhZ2VkLCAweDEwMDAwLCAzLCBzaGFyZT03KSBhcyBzb3VyY2U6CiAgICAgICAgaWYgbm90IGRsbC5TZXRGaWxlSW5mb3JtYXRpb25CeUhhbmRsZShzb3VyY2UsIDIyLCBjdHlwZXMuYnlyZWYoYnVmKSwgc2l6ZSk6ICAjIEZpbGVSZW5hbWVJbmZvRXgKICAgICAgICAgICAgcmFpc2UgUmVmdXNlZChmIldpbmRvd3Mg5pyq5a6M5oiQ5a6J5YWo5Y6f5a2Q5pu/5o2i77yI5Luj56CBIHtjdHlwZXMuZ2V0X2xhc3RfZXJyb3IoKX3vvInvvIzljp/ntKLlvJXlj4rlpIfku73kv53nlZnjgIIiKQoKCmRlZiBjb21taXRfcGxhbihsaXZlLCBwbGFuX2lkLCB1bmRvKToKICAgIGFyZWEgPSBCQUNLVVBTIC8gcGxhbl9pZAogICAgb3JkaW5hcnkoYXJlYSwgZm9sZGVyPVRydWUpCiAgICBtYXJrZXIgPSBhcmVhIC8gInBsYW4uanNvbiIKICAgIG9yZGluYXJ5KG1hcmtlcikKICAgIHdpdGggbWFya2VyLm9wZW4oInJiIikgYXMgc3RyZWFtOgogICAgICAgIGJsb2NrID0gc3RyZWFtLnJlYWQoNDA5NykKICAgIHJlcXVpcmUobGVuKGJsb2NrKSA8PSA0MDk2LCAi5L+u5aSN6aKE6KeI6K6w5b2V5peg5pWI44CCIikKICAgIHBsYW4gPSBqc29uLmxvYWRzKGJsb2NrKQogICAgcmVxdWlyZShpc2luc3RhbmNlKHBsYW4sIGRpY3QpIGFuZCBzZXQocGxhbikgPT0geyJmb3JtYXQiLCAic2Vzc2lvbiIsICJkYXRhYmFzZSIsICJvcmlnaW5hbF9zaGEyNTYiLCAicmVwYWlyZWRfc2hhMjU2In0KICAgICAgICAgICAgYW5kIHBsYW5bImZvcm1hdCJdID09IDEgYW5kIHBsYW5bImRhdGFiYXNlIl0gPT0gbGl2ZS5uYW1lIGFuZCBkaWdlc3Rfb2socGxhblsib3JpZ2luYWxfc2hhMjU2Il0pCiAgICAgICAgICAgIGFuZCBkaWdlc3Rfb2socGxhblsicmVwYWlyZWRfc2hhMjU2Il0pLCAi5L+u5aSN6aKE6KeI5LiN5bGe5LqO5b2T5YmN5pWw5o2u5bqT44CCIikKICAgIHNlc3Npb24gPSB1dWlkX3RleHQocGxhblsic2Vzc2lvbiJdKQogICAgb3JpZ2luYWwsIHJlcGFpcmVkID0gYXJlYSAvICJvcmlnaW5hbC5zcWxpdGUiLCBhcmVhIC8gInJlcGFpcmVkLnNxbGl0ZSIKICAgIHJlcXVpcmUoc2hhKG9yaWdpbmFsKSA9PSBwbGFuWyJvcmlnaW5hbF9zaGEyNTYiXSBhbmQgc2hhKHJlcGFpcmVkKSA9PSBwbGFuWyJyZXBhaXJlZF9zaGEyNTYiXSwKICAgICAgICAgICAgIuWkh+S7veaIluS/ruWkjeWJr+acrOW3suWPmOWMlu+8jOacquabv+aNoue0ouW8leOAgiIpCiAgICBmb3JtZXIsIHRhcmdldCwgY29scyA9IHNwbGl0X2luZGV4KG9yaWdpbmFsLCBzZXNzaW9uKQogICAgY29waWVkX2RpZmYob3JpZ2luYWwsIHJlcGFpcmVkLCBzZXNzaW9uLCBmb3JtZXIsIHRhcmdldCwgY29scykKICAgIGFmdGVyID0gb3JpZ2luYWwgaWYgdW5kbyBlbHNlIHJlcGFpcmVkCiAgICBwcmV2aW91c19oYXNoLCBuZXh0X2hhc2ggPSAoKHBsYW5bInJlcGFpcmVkX3NoYTI1NiJdLCBwbGFuWyJvcmlnaW5hbF9zaGEyNTYiXSkgaWYgdW5kbwogICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgIGVsc2UgKHBsYW5bIm9yaWdpbmFsX3NoYTI1NiJdLCBwbGFuWyJyZXBhaXJlZF9zaGEyNTYiXSkpCiAgICBzdGFnZSA9IGFyZWEgLyAoc3RyKHV1aWQudXVpZDQoKSkgKyAiLmF0b21pYyIpCiAgICBjb3B5X2ZzeW5jZWQoYWZ0ZXIsIHN0YWdlKQogICAgdHJ5OgogICAgICAgIHJlcXVpcmUoc2hhKHN0YWdlKSA9PSBuZXh0X2hhc2gsICLnlKjkuo7mm7/mjaLnmoTlia/mnKzml6Dms5Xpqozor4HjgIIiKQogICAgICAgIHdpdGggbG9ja2VkX2xpdmUobGl2ZSkgYXMgYm9keToKICAgICAgICAgICAgbm9fc2lkZWNhcnMobGl2ZSkKICAgICAgICAgICAgcmVxdWlyZShoYXNobGliLmZpbGVfZGlnZXN0KGJvZHksICJzaGEyNTYiKS5oZXhkaWdlc3QoKSA9PSBwcmV2aW91c19oYXNoLAogICAgICAgICAgICAgICAgICAgICLlvZPliY3mlbDmja7lupPlt7Llj5jljJbvvIzmnKrmm7/mjaLvvJvkuKTku73pooTop4jmlofku7bku43kv53nlZnjgIIiKQogICAgICAgICAgICBhdG9taWNfaW5zdGFsbChzdGFnZSwgbGl2ZSkKICAgIGZpbmFsbHk6CiAgICAgICAgc3RhZ2UudW5saW5rKG1pc3Npbmdfb2s9VHJ1ZSkKICAgIGlmIHVuZG86CiAgICAgICAgcHJpbnQoIuW3sui/mOWOn+mihOiniOaXtueahOWOn+e0ouW8leOAguayoeacieWIoOmZpOS7u+S9leS8muivneaIluWkh+S7veOAgiIpCiAgICBlbHNlOgogICAgICAgIHByaW50KGYi5bey5L+u5aSN5LiA56yU5Lya6K+d57Si5byV44CC5Y6f57Si5byV5LuN5L+d55WZ77yM5YWz6Zet5YmN5Y+v5pKk6ZSA77ya5ZCv5YqoQUkuYmF0IC0tY29kZXggLS1yZXBhaXItbW92ZWQtc2Vzc2lvbiB1bmRvIHtwbGFuX2lkfSIpCiAgICAgICAgcHJpbnQoZiLnlKjljp/kvJror50gSUQg57ut6IGK77ya5ZCv5YqoQUkuYmF0IC0tY29kZXggZXhlYyByZXN1bWUge3Nlc3Npb259IikKCgpkZWYgbWFpbigpOgogICAgcmVxdWlyZShvcy5uYW1lID09ICJudCIsICLmraTkv67lpI3lj6rlnKggV2luZG93cyDkvr/mkLrljIXkuK3kvb/nlKjjgIIiKQogICAgcGFyc2VyID0gYXJncGFyc2UuQXJndW1lbnRQYXJzZXIoZGVzY3JpcHRpb249IuWPquS/ruWkjeS4gOeslOW3suaQrOenu+eahCBDb2RleCDkvJror53ntKLlvJXjgIIiKQogICAgcGFyc2VyLmFkZF9hcmd1bWVudCgiYWN0aW9uIiwgY2hvaWNlcz0oInByZXZpZXciLCAiYXBwbHkiLCAidW5kbyIpKQogICAgcGFyc2VyLmFkZF9hcmd1bWVudCgiaWQiKQogICAgY2hvc2VuID0gcGFyc2VyLnBhcnNlX2FyZ3MoKQogICAgdG9rZW4gPSB1dWlkX3RleHQoY2hvc2VuLmlkKQogICAgb3JkaW5hcnkoUGF0aChvcy5wYXRoLmFic3BhdGgoX19maWxlX18pKSkKICAgIG9yZGluYXJ5KFJPT1QgLyAicnVuLWNvZGV4LnBzMSIpCiAgICBsb2NrID0gUk9PVCAvICIuY29kZXgtcG9ydGFibGUuaW5zdGFuY2UubG9jayIKICAgIG9yZGluYXJ5KGxvY2ssIG1pc3Npbmc9VHJ1ZSkKICAgIHdpdGggb3duX2hhbmRsZShsb2NrLCAweEMwMDAwMDAwLCA0KToKICAgICAgICBsaXZlID0gc3RhdGVfZmlsZSgpCiAgICAgICAgaWYgY2hvc2VuLmFjdGlvbiA9PSAicHJldmlldyI6CiAgICAgICAgICAgIHByZXZpZXcobGl2ZSwgdG9rZW4pCiAgICAgICAgZWxzZToKICAgICAgICAgICAgY29tbWl0X3BsYW4obGl2ZSwgdG9rZW4sIGNob3Nlbi5hY3Rpb24gPT0gInVuZG8iKQoKCmlmIF9fbmFtZV9fID09ICJfX21haW5fXyI6CiAgICB0cnk6CiAgICAgICAgbWFpbigpCiAgICBleGNlcHQgUmVmdXNlZCBhcyBlcnJvcjoKICAgICAgICBwcmludChmIltDT0RFWC1SRVBBSVItU1RPUF0ge2Vycm9yfSIsIGZpbGU9c3lzLnN0ZGVycikKICAgICAgICBzeXMuZXhpdCgyKQogICAgZXhjZXB0IChPU0Vycm9yLCBzcWxpdGUzLkVycm9yLCBWYWx1ZUVycm9yLCBUeXBlRXJyb3IsIEtleUVycm9yLCBSZWN1cnNpb25FcnJvcik6CiAgICAgICAgcHJpbnQoIltDT0RFWC1SRVBBSVItU1RPUF0g5peg5rOV5a6J5YWo5a6M5oiQ57Si5byV5pON5L2c77yb5LiN5Lya6Ieq5Yqo5riF5bqT44CC6K+35L+d55WZ5omA5pyJ5aSH5Lu944CCIiwgZmlsZT1zeXMuc3RkZXJyKQogICAgICAgIHN5cy5leGl0KDIpCg=="]}
OWNER_BASE = "8daf04900f1858e1321b7bfabdb8ffdcce16820ed8f515a215047a699ad29cfc"


def check(ok, why):
    if not ok:
        raise AssertionError(why)


def identity(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def seal(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def prepare_candidate(root, tree, stable):
    cleanup = root / tree["CLEANER"]
    manifest = json.loads(base64.b64decode(cleanup.read_bytes().split(b"# AI_FACTORY_BASE64:", 1)[1].strip(),
                                           validate=True))
    template = tree["public_source"](tree["CLEANER"], tree["TEMPLATE_BLOB"])
    owner = {name: value.copy() for name, value in stable.items()}
    owner[tree["CLEANER"]] = identity(template)
    cherry = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
    owner[cherry] = {"git_blob": "HEAD:" + cherry}
    check(seal(owner) == OWNER_BASE, "qualifying source differs from approved pre-fix package")
    fixed = {}
    for name, (blob, encoded) in PATCH.items():
        data = base64.b64decode(encoded, validate=True)
        check(hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() == blob, "candidate source is not exact")
        meta = identity(data)
        check(name in manifest or name == "tool/codex-repair-resume.py", "unexpected new package member")
        manifest[name] = [meta["size"], meta["sha256"]]
        fixed[name] = owner[name] = meta
        (root / name).write_bytes(data)

    encoded = json.dumps(manifest, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")
    boot = "\n".join(f"    '{n}' = '{x[1]}'" for n, x in sorted(manifest.items()) if
                     n.casefold() in {"tool/portable-reset.py", "tool/python/lib/site-packages/distutils-precedence.pth"}
                     or n.casefold().startswith("tool/python/") and n.count("/") == 2)
    rendered = template.decode("utf-8-sig")
    for marker, value in (("@@FACTORY_SHA@@", hashlib.sha256(encoded).hexdigest()),
                          ("# @@BOOTSTRAP@@", boot),
                          ("@@FACTORY_DATA@@", base64.b64encode(encoded).decode("ascii"))):
        check(rendered.count(marker) == 1, "packaged cleaner marker drifted")
        rendered = rendered.replace(marker, value)
    clean = rendered.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8-sig")
    cleanup.write_bytes(clean)
    fixed[tree["CLEANER"]] = identity(clean)
    candidate = {**stable, **fixed}
    print(f"REPAIR_PRODUCT_PINS owner={seal(owner)} tree={seal(candidate)} "
          f"cleaner={fixed[tree['CLEANER']]['sha256']} files={len(candidate)}", flush=True)
    return candidate


@contextmanager
def simulated_live_launcher_lock(file):
    dll = ctypes.WinDLL("kernel32", use_last_error=True)
    dll.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                              ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    dll.CreateFileW.restype = wintypes.HANDLE
    dll.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = dll.CreateFileW(str(file), 0xC0000000, 0, None, 4, 0x80, None)
    check(handle not in (None, ctypes.c_void_p(-1).value), "test could not represent an already-running portable launcher")
    try:
        yield
    finally:
        dll.CloseHandle(handle)


def exercise(parent, source, host, native, resume, api, proof):
    command = native["CMD"]
    env = native["fixture_environment"](host)
    destination = parent / "Moved AI 便攜"
    sentinel = host / "sentinel.txt"
    sentinel.write_bytes(b"outside synthetic file intact")
    with resume["local_responses"](api) as (uri, observed):
        settings = {"OPENAI_API_KEY": api["MARKER"], "CODEX_AUTH_MODE": "api", "CODEX_PROVIDER_MODE": "custom_provider",
                    "CODEX_BASE_URL": uri, "CODEX_MODEL": resume["MODEL"], "CODEX_PROXY_ENABLED": "false",
                    "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_DISABLE_APPS": "true",
                    "CODEX_ENABLE_PLUGINS": "false", "CODEX_STARTUP_INTERACTIVE": "false"}
        payload = "".join(f'$env:{k} = "{v}"\n' for k, v in settings.items()).encode()
        (source / "env.local.ps1").write_bytes(payload)
        (source / "work").mkdir(exist_ok=True)

        def command_at(root, args):
            argv = [str(command), "/d", "/v:off", "/c", "启动AI.bat", "--codex", *args]
            with subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT) as child:
                try:
                    result = child.communicate(timeout=85)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(command.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                                   capture_output=True, timeout=8, check=False)
                    raise AssertionError("owned Windows command exceeded its deadline") from None
            return child.returncode, result

        def actual_turn(root, name, args):
            rc, text = command_at(root, ["exec", "--skip-git-repo-check", "--json", "--output-last-message", name + ".txt", *args])
            events = list(resume["timeline"](text))
            ids = [row.get("thread_id") for row in events if row.get("type") == "thread.started"]
            check(rc == 0 and len(ids) == 1 and any(row.get("type") == "turn.completed" for row in events)
                  and observed.qsize() == 1, "native turn did not complete on the expected local fixture")
            result = observed.get_nowait()
            check(result[0], "real narrow repair test did not keep the expected model endpoint")
            return ids[0], result[2]

        seed, _ = actual_turn(source, "initialize-history", [resume["SEED"]])
        other, _ = actual_turn(source, "unelected-history", [resume["SEED"]])
        initial, prior_path = proof["find_threads_db"](source, seed)
        _, other_path = proof["find_threads_db"](source, other)
        with closing(sqlite3.connect(initial, timeout=5)) as db:
            for item, name in ((seed, "原自取名稱甲"), (other, "另一個會話乙")):
                check(db.execute("UPDATE threads SET name=?,is_pinned=1 WHERE id=?", (name, item)).rowcount == 1,
                      "native synthetic name/pin metadata failed to initialize")
            db.commit()
        seed_rel, other_rel = prior_path.relative_to(source), other_path.relative_to(source)
        original_rollout, other_rollout = prior_path.read_bytes(), other_path.read_bytes()
        relative_index = initial.relative_to(source)
        source.rename(destination)
        index = destination / relative_index
        before = proof["hash_file"](index)

        def repair(action, key, success):
            rc, log = command_at(destination, ["--repair-moved-session", action, key])
            tape = log.decode("utf-8", errors="replace")
            fixed = [word for word in ("[CODEX-REPAIR-STOP]", "正在使用", "未改变", "已还原", "已修复", "已变化",
                                     "日志文件", "副本", "安全原子替换", "原索引及备份保留", "source digest", "packaged")
                     if word in tape]
            print(f"REPAIR_SCENARIO action={action} rc={rc} expected_success={success} safe_markers={fixed}", flush=True)
            check((rc == 0) == success and observed.empty(), "maintenance gave an unexpected exit or invoked a model")
            return tape

        with simulated_live_launcher_lock(destination / ".codex-portable.instance.lock"):
            repair("preview", seed, False)
        repair("preview", str(uuid.uuid4()), False)
        log = repair("preview", seed, True)
        plan = re.search(r"修复 ID：([a-f0-9-]{36})", log)
        check(plan is not None and proof["hash_file"](index) == before,
              "preview did not preserve the original or emit its own repair reference")
        backup = destination / "sqlite/resume-repair-backups" / plan[1] / "original.sqlite"
        check(proof["hash_file"](backup) == before, "prepared backup not byte-identical to original")
        repair("apply", plan[1], True)
        repaired = proof["hash_file"](index)
        check(repaired != before, "explicit repair did not change the intended live index")
        repair("undo", plan[1], True)
        check(proof["hash_file"](index) == before, "explicit undo did not restore exact index bytes")
        repair("apply", plan[1], True)
        check(proof["hash_file"](index) == repaired, "repeat explicit apply differs from its qualified copy")

        saved, context = actual_turn(destination, "rescued-history", ["resume", seed, resume["CONTINUE"]])
        check(saved == seed and context == (("user", resume["SEED"]), ("assistant", api["RETURN"]),
                                              ("user", resume["CONTINUE"])), "actual resume did not recover old context")
        again, following = actual_turn(destination, "rescued-again", ["resume", seed, resume["CONTINUE"]])
        check(again == seed and following[:2] == context[:2], "second native resume after repair lost its original context")
        check((destination / seed_rel).read_bytes().startswith(original_rollout) and
              (destination / seed_rel).stat().st_size > len(original_rollout) and
              (destination / other_rel).read_bytes() == other_rollout, "native continuation changed unrelated history")
        with closing(proof["readonly"](index)) as db:
            db.row_factory = sqlite3.Row
            rows = {r["id"]: dict(r) for r in db.execute("SELECT * FROM threads WHERE id IN (?,?)", (seed, other))}
        check(rows[seed]["name"] == "原自取名稱甲" and rows[seed]["is_pinned"] == 1 and
              rows[other]["name"] == "另一個會話乙" and rows[other]["is_pinned"] == 1,
              "repair lost native name or pin metadata")
        changed_native = proof["hash_file"](index)
        check(changed_native != repaired, "native second turn did not advance its index metadata")
        reject = repair("undo", plan[1], False)
        check("已变化" in reject and proof["hash_file"](index) == changed_native
              and proof["hash_file"](backup) == before, "undo overwrote newer index or lost its original snapshot")
        check((destination / "env.local.ps1").read_bytes() == payload, "tool changed portable preferences")
        print("PASS preview and explicit two-phase repair; exact rollback; two genuine resumed turns; protects newer metadata",
              flush=True)
    check(not source.exists() and sentinel.read_bytes() == b"outside synthetic file intact" and
          not any(file.is_file() and file != sentinel for file in host.rglob("*")),
          "opt-in repair accessed the detached original path or changed fake-host files")
    return destination


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    tree = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    resume = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))
    api = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    proof = runpy.run_path(str(HERE.with_name("codex-rebase-index-proof.py")))
    with tempfile.TemporaryDirectory(prefix="ai-optional-index-repair-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        source, host, archive = parent / "AI Portable", parent / "fake-host", parent / "public.zip"
        host.mkdir()
        tree["download_baseline"](archive)
        original = tree["stage_tree"](archive, source)
        pins = prepare_candidate(source, tree, original)
        current = exercise(parent, source, host, native, resume, api, proof)
        tree["assert_unchanged"](current, pins)
        print("PASS exact candidate package files unchanged; expanded to disposable tree only", flush=True)


if __name__ == "__main__":
    main()
