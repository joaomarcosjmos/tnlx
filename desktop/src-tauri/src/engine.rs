use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Read, Write};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::{mpsc, Arc, Mutex};
use std::time::Duration;

const MAX: usize = 1024 * 1024;
type Reply = Result<Value, &'static str>;

fn decode(line: &str, id: &str) -> Reply {
    let value: Value = serde_json::from_str(line).map_err(|_| "protocol")?;
    if value["v"] != 1 || value["id"] != id || !value["ok"].is_boolean() {
        return Err("protocol");
    }
    Ok(value)
}

struct Process {
    child: Child,
    input: Option<ChildStdin>,
    replies: mpsc::Receiver<Vec<u8>>,
    seq: u64,
}

impl Drop for Process {
    fn drop(&mut self) {
        self.input.take();
        // EOF asks the helper to exit without touching detached SSH processes.
        for _ in 0..15 {
            if let Ok(Some(_)) = self.child.try_wait() {
                return;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

impl Process {
    fn start() -> Result<Self, &'static str> {
        let path = std::env::current_exe()
            .map_err(|_| "offline")?
            .with_file_name(format!("tnlx-engine{}", std::env::consts::EXE_SUFFIX));
        let mut cmd = Command::new(path);
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x08000000);
        }
        let mut child = cmd
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| "offline")?;
        let input = child.stdin.take();
        let stdout = child.stdout.take().ok_or("offline")?;
        let (sender, replies) = mpsc::sync_channel(1);
        std::thread::spawn(move || {
            let mut reader = BufReader::new(stdout);
            loop {
                let mut bytes = vec![];
                let result = reader
                    .by_ref()
                    .take(MAX as u64 + 1)
                    .read_until(b'\n', &mut bytes);
                if result.is_err()
                    || !bytes.ends_with(b"\n")
                    || bytes.len() > MAX
                    || sender.send(bytes).is_err()
                {
                    break;
                }
            }
        });
        let mut proc = Self {
            child,
            input,
            replies,
            seq: 0,
        };
        if proc.call(json!({"op":"hello"}))?["ok"] != true {
            return Err("protocol");
        }
        Ok(proc)
    }

    fn call(&mut self, mut req: Value) -> Reply {
        self.seq += 1;
        let id = self.seq.to_string();
        req["v"] = json!(1);
        req["id"] = json!(id);
        let mut line = serde_json::to_vec(&req).map_err(|_| "invalid")?;
        if line.len() >= MAX {
            return Err("limit");
        }
        line.push(b'\n');
        self.input
            .as_mut()
            .ok_or("offline")?
            .write_all(&line)
            .map_err(|_| "offline")?;
        let n = req["targets"].as_array().map_or(0, Vec::len);
        let bytes = self
            .replies
            .recv_timeout(Duration::from_secs(15 + 5 * n as u64))
            .map_err(|e| match e {
                mpsc::RecvTimeoutError::Timeout => "timeout",
                _ => "offline",
            })?;
        decode(std::str::from_utf8(&bytes).map_err(|_| "protocol")?, &id)
    }
}

#[derive(Default)]
struct Session {
    process: Option<Process>,
    // Store only native picker selections. Replay them after a helper restart.
    profile: Option<Value>,
    csv: Option<Value>,
}

impl Session {
    fn request(&mut self, req: Value) -> Reply {
        if self.process.is_none() {
            if !matches!(
                req["op"].as_str(),
                Some("snapshot" | "selectSource" | "tick")
            ) {
                return Err("offline");
            }
            let mut process = Process::start()?;
            for selection in [&self.profile, &self.csv].into_iter().flatten() {
                let reply = process.call(selection.clone())?;
                if reply["ok"] != true && req["op"] != "selectSource" {
                    return Ok(reply);
                }
            }
            self.process = Some(process);
        }
        let result = self.process.as_mut().ok_or("offline")?.call(req.clone());
        match &result {
            Err(_) => self.process = None,
            Ok(response) if response["ok"] == true && req["op"] == "selectSource" => {
                if req["kind"] == "profile" {
                    self.profile = Some(req);
                    self.csv = None
                } else {
                    self.csv = Some(req)
                }
            }
            _ => {}
        }
        result
    }
}

#[derive(Clone, Default)]
pub struct Engine(Arc<Mutex<Session>>);

impl Engine {
    pub async fn send(&self, req: Value) -> Reply {
        let inner = self.0.clone();
        tauri::async_runtime::spawn_blocking(move || {
            inner.lock().map_err(|_| "offline")?.request(req)
        })
        .await
        .map_err(|_| "offline")?
    }
    pub fn shutdown(&self) {
        if let Ok(mut session) = self.0.lock() {
            session.process = None;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rejects_incompatible_or_unrelated_replies() {
        assert!(decode(r#"{"v":2,"id":"1","ok":true}"#, "1").is_err());
        assert!(decode(r#"{"v":1,"id":"2","ok":true}"#, "1").is_err());
        assert!(decode("bad", "1").is_err());
        assert!(decode(r#"{"v":1,"id":"1","ok":true}"#, "1").is_ok());
    }
}
