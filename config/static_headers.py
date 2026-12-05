def add_static_headers(headers, path, url):
    if url.endswith("/js/try-on-pose-worker.js"):
        headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'"
        )
