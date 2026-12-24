//! Four bounded workers share one immutable native snapshot over multiplexed stdio.
use super::*;
use std::sync::{Mutex, mpsc::sync_channel};
pub fn serve(
    index: &native_search::Index,
    lines: impl Iterator<Item = io::Result<String>>,
    valid: impl Fn() -> bool + Sync,
) -> Result<()> {
    std::thread::scope(|scope| -> Result<()> {
        let (tx, rx) = sync_channel::<Value>(8);
        let queue = std::sync::Arc::new(Mutex::new(rx));
        let valid = &valid;
        let workers = (0..4)
            .map(|_| {
                let queue = queue.clone();
                scope.spawn(move || -> io::Result<()> {
                    loop {
                        let Ok(m) = queue
                            .lock()
                            .map_err(|_| io::Error::other("queue unavailable"))?
                            .recv()
                        else {
                            break;
                        };
                        let mut handler = |q: &Value| {
                            if !valid() {
                                return Err("snapshot changed".into());
                            }
                            let result = index.search(q)?;
                            if !valid() {
                                return Err("snapshot changed".into());
                            }
                            Ok(result)
                        };
                        let response = dispatch(&m, &mut handler).unwrap_or_else(|_| {
                            json!({
                                "jsonrpc":"2.0", "id":m["id"],
                                "error":{"code":-32603,
                                    "message":"Search unavailable; check snapshot and restart"}
                            })
                        });
                        let mut out = io::stdout().lock();
                        writeln!(out, "{response}")?;
                        out.flush()?;
                    }
                    Ok(())
                })
            })
            .collect::<Vec<_>>();
        drop(queue);
        for line in lines {
            let request =
                serde_json::from_str::<Value>(&line?).unwrap_or_else(|_| json!({"id":null}));
            if request.get("id").is_some() {
                tx.send(request)?;
            }
        }
        drop(tx);
        for worker in workers {
            worker.join().map_err(|_| "search worker failed")??;
        }
        Ok(())
    })
}
