#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::TcpListener;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use tauri::{Manager, RunEvent, State};

struct EngineState {
    port: u16,
    child: Mutex<Option<Child>>,
}

#[tauri::command]
fn engine_port(state: State<'_, EngineState>) -> u16 {
    state.port
}

fn pick_port() -> u16 {
    if TcpListener::bind(("127.0.0.1", 47822)).is_ok() {
        return 47822;
    }
    TcpListener::bind(("127.0.0.1", 0))
        .and_then(|l| l.local_addr())
        .map(|a| a.port())
        .unwrap_or(47822)
}

fn find_repo_root() -> Option<PathBuf> {
    if let Ok(env_root) = std::env::var("FORGE_REPO_ROOT") {
        let p = PathBuf::from(env_root);
        if p.join("engine").is_dir() {
            return Some(p);
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        let mut cur = exe.parent().map(PathBuf::from);
        while let Some(dir) = cur {
            if dir.join("engine").is_dir() && dir.join("pyproject.toml").is_file() {
                return Some(dir);
            }
            cur = dir.parent().map(PathBuf::from);
        }
    }
    if let Ok(cwd) = std::env::current_dir() {
        let mut cur = Some(cwd);
        while let Some(dir) = cur {
            if dir.join("engine").is_dir() && dir.join("pyproject.toml").is_file() {
                return Some(dir);
            }
            cur = dir.parent().map(PathBuf::from);
        }
    }
    // Compile-time fallback for local dev/bundled builds
    let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    let root = manifest_dir.parent().and_then(|p| p.parent()).map(PathBuf::from);
    if let Some(r) = root {
        if r.join("engine").is_dir() {
            return Some(r);
        }
    }
    None
}

fn spawn_engine(port: u16) -> Option<Child> {
    let repo_root = find_repo_root()?;
    let venv_python = repo_root.join(".venv").join("bin").join("python");
    let python_bin = if venv_python.is_file() {
        venv_python
    } else {
        PathBuf::from("python3")
    };

    Command::new(python_bin)
        .current_dir(&repo_root)
        .args(["-m", "engine.main", "--port", &port.to_string()])
        .stdout(Stdio::null())
        .stderr(Stdio::inherit())
        .spawn()
        .ok()
}

fn main() {
    let port = pick_port();
    let child = spawn_engine(port);

    let app = tauri::Builder::default()
        .manage(EngineState {
            port,
            child: Mutex::new(child),
        })
        .invoke_handler(tauri::generate_handler![engine_port])
        .build(tauri::generate_context!())
        .expect("error while building Forge");

    app.run(|app_handle, event| {
        if let RunEvent::Exit = event {
            if let Some(state) = app_handle.try_state::<EngineState>() {
                if let Ok(mut guard) = state.child.lock() {
                    if let Some(mut c) = guard.take() {
                        let _ = c.kill();
                        let _ = c.wait();
                    }
                }
            }
        }
    });
}
