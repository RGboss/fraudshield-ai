use std::net::{TcpStream, ToSocketAddrs};
use std::time::Duration;

use tauri::{WebviewUrl, WebviewWindowBuilder};

const DASHBOARD_URL: &str =
    "https://fraudshield-ai-backend-1072456529495.asia-south1.run.app/dashboard";
const DASHBOARD_HOST: &str =
    "fraudshield-ai-backend-1072456529495.asia-south1.run.app:443";

fn remote_dashboard_reachable() -> bool {
    let Ok(addrs) = DASHBOARD_HOST.to_socket_addrs() else {
        return false;
    };
    addrs.into_iter().any(|addr| {
        TcpStream::connect_timeout(&addr, Duration::from_secs(3)).is_ok()
    })
}

pub fn run() {
    tauri::Builder::default()
        .setup(|app| {
            let url = if remote_dashboard_reachable() {
                WebviewUrl::External(DASHBOARD_URL.parse().expect("valid dashboard URL"))
            } else {
                WebviewUrl::App("index.html".into())
            };

            WebviewWindowBuilder::new(app, "main", url)
                .title("FraudShield AI")
                .inner_size(1280.0, 800.0)
                .min_inner_size(960.0, 600.0)
                .build()?;

            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running FraudShield AI desktop application");
}
