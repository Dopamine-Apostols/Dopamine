use crate::platform;
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::mpsc::{self, Receiver};
use std::thread;

#[derive(Debug, Clone)]
pub enum TaskEvent {
    Line(String),
    Progress { current: u32, total: u32, label: String },
    Finished { ok: bool, summary: String },
}

pub struct TaskRunner {
    pub active_name: Option<String>,
    rx: Option<Receiver<TaskEvent>>,
}

impl TaskRunner {
    pub fn new() -> Self {
        Self {
            active_name: None,
            rx: None,
        }
    }

    pub fn is_busy(&self) -> bool {
        self.rx.is_some()
    }

    pub fn start_python(&mut self, root: PathBuf, label: &str, args: Vec<String>) {
        if self.is_busy() {
            return;
        }
        let (tx, rx) = mpsc::channel();
        self.active_name = Some(label.to_string());
        self.rx = Some(rx);
        let label_owned = label.to_string();

        thread::spawn(move || {
            let exe_suffix = if cfg!(windows) { ".exe" } else { "" };
            let rust_cli_candidates = [
                root.join(format!("target/release/dopamine{exe_suffix}")),
                root.join(format!("target/debug/dopamine{exe_suffix}")),
            ];
            let rust_cli = rust_cli_candidates.into_iter().find(|p| p.is_file());

            let (mut cmd, display_cmd) = if let Some(cli_bin) = rust_cli {
                let mut c = Command::new(&cli_bin);
                c.args(&args);
                let disp = format!("$ {} {}", cli_bin.display(), args.join(" "));
                (c, disp)
            } else {
                let py = platform::python_command();
                let mut c = Command::new(py);
                c.arg("-u").arg(root.join("dopamine.py")).args(&args);
                let disp = format!("$ {py} dopamine.py {}", args.join(" "));
                (c, disp)
            };
            cmd.current_dir(&root)
                .stdout(Stdio::piped())
                .stderr(Stdio::piped());

            let _ = tx.send(TaskEvent::Line(display_cmd));

            match cmd.spawn() {
                Err(e) => {
                    let _ = tx.send(TaskEvent::Line(format!("spawn error: {e}")));
                    let _ = tx.send(TaskEvent::Finished {
                        ok: false,
                        summary: format!("{label_owned} failed to start: {e}"),
                    });
                }
                Ok(mut child) => {
                    let stdout = child.stdout.take();
                    let stderr = child.stderr.take();
                    let tx_err = tx.clone();

                    let err_thread = stderr.map(|se| {
                        thread::spawn(move || {
                            for line in BufReader::new(se).lines().map_while(Result::ok) {
                                let _ = tx_err.send(TaskEvent::Line(format!("[err] {line}")));
                            }
                        })
                    });

                    if let Some(so) = stdout {
                        for line in BufReader::new(so).lines().map_while(Result::ok) {
                            if let Some((cur, tot, msg)) = parse_step(&line) {
                                let _ = tx.send(TaskEvent::Progress {
                                    current: cur,
                                    total: tot,
                                    label: msg,
                                });
                            }
                            let _ = tx.send(TaskEvent::Line(line));
                        }
                    }

                    if let Some(t) = err_thread {
                        let _ = t.join();
                    }

                    match child.wait() {
                        Ok(status) => {
                            let ok = status.success();
                            let summary = if ok {
                                format!("{label_owned} completed")
                            } else {
                                format!("{label_owned} exited with code {:?}", status.code())
                            };
                            let _ = tx.send(TaskEvent::Finished { ok, summary });
                        }
                        Err(e) => {
                            let _ = tx.send(TaskEvent::Finished {
                                ok: false,
                                summary: format!("{label_owned} wait failed: {e}"),
                            });
                        }
                    }
                }
            }
        });
    }

    pub fn poll(&mut self) -> Vec<TaskEvent> {
        let mut events = Vec::new();
        let mut done = false;
        if let Some(rx) = &self.rx {
            while let Ok(ev) = rx.try_recv() {
                if matches!(ev, TaskEvent::Finished { .. }) {
                    done = true;
                }
                events.push(ev);
            }
        }
        if done {
            self.rx = None;
            self.active_name = None;
        }
        events
    }
}

pub fn parse_step(line: &str) -> Option<(u32, u32, String)> {
    let rest = line.strip_prefix("step ")?;
    let (frac, label) = rest.split_once(':')?;
    let (cur, tot) = frac.split_once('/')?;
    Some((
        cur.trim().parse().ok()?,
        tot.trim().parse().ok()?,
        label.trim().to_string(),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_step_progress() {
        let parsed = parse_step("step 4/8: Bridging version symbols").expect("step");
        assert_eq!(parsed, (4, 8, "Bridging version symbols".to_string()));
        assert!(parse_step("normal log line").is_none());
    }
}
