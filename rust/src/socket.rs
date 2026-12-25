//! Local Unix bridge. One connection per message keeps client IDs isolated.
use super::*;
use std::io::Read;
use std::os::unix::net::{UnixListener, UnixStream};
use std::time::Duration;

fn handle(
    mut stream: UnixStream,
    index: &native_search::Index,
    valid: &(impl Fn() -> bool + Sync),
) -> Result<()> {
    stream.set_read_timeout(Some(Duration::from_secs(10)))?;
    stream.set_write_timeout(Some(Duration::from_secs(10)))?;
    let mut line = String::new();
    BufReader::new(&stream).take(65537).read_line(&mut line)?;
    if line.len() > 65536 || !line.ends_with('\n') {
        return Err("invalid frame".into());
    }
    let m: Value = serde_json::from_str(&line)?;
    let reply=dispatch(&m,&mut |q|{
    if !valid(){return Err("stale snapshot".into());}
    let answer=index.search(q)?;
    if !valid(){return Err("stale snapshot".into());}
    eprintln!("search complete pid={}",std::process::id());
    Ok(answer)
 }).unwrap_or_else(|_|json!({"jsonrpc":"2.0","id":m["id"],"error":{"code":-32603,"message":"search unavailable"}}));
    writeln!(stream, "{reply}")?;
    Ok(())
}
pub fn serve(index: &native_search::Index, valid: impl Fn() -> bool + Sync) -> Result<()> {
    let dir = tempfile::Builder::new().prefix("kwr-").tempdir_in("/tmp")?;
    use std::os::unix::fs::PermissionsExt;
    std::fs::set_permissions(dir.path(), std::fs::Permissions::from_mode(0o700))?;
    let path = dir.path().join("mcp.sock");
    let listener = UnixListener::bind(&path)?;
    println!("{}", path.display());
    io::stdout().flush()?;
    std::thread::scope(|s| {
        for _ in 0..4 {
            s.spawn(|| {
                while let Ok((stream, _)) = listener.accept() {
                    if handle(stream, index, &valid).is_err() {
                        eprintln!("request rejected");
                    }
                }
            });
        }
    });
    Err("listener stopped".into())
}
pub fn bridge(path: &std::path::Path) -> Result<()> {
    for line in io::stdin().lock().lines() {
        let line = line?;
        let m: Value = serde_json::from_str(&line)?;
        if m.get("id").is_none() {
            continue;
        }
        let mut stream = UnixStream::connect(path)?;
        writeln!(stream, "{line}")?;
        let mut reply = String::new();
        BufReader::new(stream).read_line(&mut reply)?;
        if reply.is_empty() {
            return Err("missing response".into());
        }
        print!("{reply}");
        io::stdout().flush()?;
    }
    Ok(())
}
