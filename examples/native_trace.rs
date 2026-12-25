//! Record four synchronized streams against an explicitly selected local MCP executable.
use serde_json::{Value, json};
use std::{
    fs::File,
    io::{BufRead, BufReader, Write},
    process::{Child, ChildStdout, Command, Stdio},
    sync::Barrier,
    time::Instant,
};
type Result<T> = std::io::Result<T>;
fn bad() -> std::io::Error {
    std::io::Error::other("invalid native search trace")
}
struct Client(Child, BufReader<ChildStdout>);
impl Drop for Client {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}
impl Client {
    fn call(&mut self, q: &Value) -> Result<Value> {
        let input = self.0.stdin.as_mut().ok_or_else(bad)?;
        let mut line = String::new();
        let start = Instant::now();
        writeln!(
            input,
            "{}",
            json!({"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"katala_search","arguments":{"query":q["query"].as_str().ok_or_else(bad)?}}})
        )?;
        input.flush()?;
        self.1.read_line(&mut line)?;
        let msg: Value = serde_json::from_str(&line)?;
        Self::parse(q, msg, start)
    }
    fn parse(q: &Value, msg: Value, start: Instant) -> Result<Value> {
        let r: Value = serde_json::from_str(
            msg["result"]["content"][0]["text"]
                .as_str()
                .ok_or_else(bad)?,
        )?;
        let ms = start.elapsed().as_secs_f64() * 1000.;
        if r["external_attempted"] != false || r["warnings"] != json!([]) {
            return Err(bad());
        }
        let urls = r["results"]
            .as_array()
            .ok_or_else(bad)?
            .iter()
            .map(|x| x["url"].clone())
            .collect::<Vec<_>>();
        Ok(
            json!({"selective_xlm":r["selective_xlm"],"secondary_e5":r["secondary_e5"],"id":q["id"],"topic":q["topic"],"ms":ms,"urls":urls,"candidates":r["candidates"],"shortlist":r["shortlist"]}),
        )
    }
}
fn main() -> Result<()> {
    let a = std::env::args_os().skip(1).collect::<Vec<_>>();
    if a.first().is_some_and(|s| s == "compare") {
        return compare(&a[1..]);
    }
    if a.len() != 8 {
        return Err(std::io::Error::other(
            "BIN INDEX MODELS CACHE INTENT WARMUP LABELS ROUNDS",
        ));
    }
    let warm: Vec<Value> = serde_json::from_reader(File::open(&a[5])?)?;
    let labels: Vec<Value> = serde_json::from_reader(File::open(&a[6])?)?;
    let rounds = a[7]
        .to_str()
        .and_then(|x| x.parse::<usize>().ok())
        .filter(|n| (1..=100).contains(n))
        .ok_or_else(bad)?;
    let total = labels.len() * rounds;
    if total == 0 || !total.is_multiple_of(4) {
        return Err(bad());
    }
    let shared = std::env::var_os("KWR_SHARED").is_some();
    let mut clients = Vec::new();
    for _ in 0..if shared { 1 } else { 4 } {
        let mut child = Command::new(&a[0])
            .arg(if shared { "native-shared" } else { "native" })
            .args(&a[1..4])
            .env_clear()
            .envs(std::env::var_os("KWR_RETENTION").map(|p| ("KWR_RETENTION", p)))
            .envs(std::env::var_os("KWR_CALIBRATE").map(|p| ("KWR_CALIBRATE", p)))
            .envs(std::env::var_os("KWR_SECTIONS").map(|p| ("KWR_SECTIONS", p)))
            .envs(std::env::var_os("KWR_RESCUE").map(|p| ("KWR_RESCUE", p)))
            .envs(std::env::var_os("KWR_FUSION").map(|p| ("KWR_FUSION", p)))
            .envs(std::env::var_os("KWR_CONTRACTS").map(|p| ("KWR_CONTRACTS", p)))
            .envs(std::env::var_os("KWR_GUIDE").map(|p| ("KWR_GUIDE", p)))
            .envs(std::env::var_os("KWR_SELECTIVE").map(|p| ("KWR_SELECTIVE", p)))
            .envs(std::env::var_os("KWR_DJANGO").map(|p| ("KWR_DJANGO", p)))
            .envs(std::env::var_os("KWR_TECH").map(|p| ("KWR_TECH", p)))
            .envs(std::env::var_os("KWR_RANK24").map(|p| ("KWR_RANK24", p)))
            .envs(std::env::var_os("KWR_RANK25").map(|p| ("KWR_RANK25", p)))
            .envs(std::env::var_os("KWR_RANK26").map(|p| ("KWR_RANK26", p)))
            .envs(std::env::var_os("KWR_RANK27").map(|p| ("KWR_RANK27", p)))
            .envs(std::env::var_os("KWR_RANK28").map(|p| ("KWR_RANK28", p)))
            .envs(std::env::var_os("KWR_RANK30").map(|p| ("KWR_RANK30", p)))
            .envs(std::env::var_os("KWR_ERRORS").map(|p| ("KWR_ERRORS", p)))
            .envs(std::env::var_os("KWR_RANK29").map(|p| ("KWR_RANK29", p)))
            .envs(std::env::var_os("KWR_COMPACT").map(|p| ("KWR_COMPACT", p)))
            .envs(std::env::var_os("KWR_XLM").map(|p| ("KWR_XLM", p)))
            .envs(std::env::var_os("KWR_PYTHON_PAGES").map(|p| ("KWR_PYTHON_PAGES", p)))
            .envs(std::env::var_os("KWR_E5_GLOSS").map(|p| ("KWR_E5_GLOSS", p)))
            .envs(std::env::var_os("KWR_TOP").map(|p| ("KWR_TOP", p)))
            .envs(std::env::var_os("KWR_CONTEXT").map(|p| ("KWR_CONTEXT", p)))
            .envs(std::env::var_os("KWR_OPERATIONS").map(|p| ("KWR_OPERATIONS", p)))
            .envs(std::env::var_os("KWR_DOMAINS").map(|p| ("KWR_DOMAINS", p)))
            .envs(std::env::var_os("KWR_FIRST").map(|p| ("KWR_FIRST", p)))
            .envs(std::env::var_os("KWR_CONTRAST").map(|p| ("KWR_CONTRAST", p)))
            .envs(std::env::var_os("KWR_BODY_MODEL").map(|p| ("KWR_BODY_MODEL", p)))
            .envs(std::env::var_os("KWR_PASSAGE_RESCUE").map(|p| ("KWR_PASSAGE_RESCUE", p)))
            .envs(std::env::var_os("KWR_DOMAIN_RECOVERY").map(|p| ("KWR_DOMAIN_RECOVERY", p)))
            .envs(std::env::var_os("KWR_SQLITE_TERMS").map(|p| ("KWR_SQLITE_TERMS", p)))
            .envs(std::env::var_os("KWR_WIDE_RERANK").map(|p| ("KWR_WIDE_RERANK", p)))
            .envs(std::env::var_os("KWR_ENCODER").map(|p| ("KWR_ENCODER", p)))
            .envs(std::env::var_os("KWR_RANKER").map(|p| ("KWR_RANKER", p)))
            .env("KWR_INTENT_MODEL", &a[4])
            .env("KWR_AUDIT", "1")
            .env("RAYON_NUM_THREADS", if shared { "8" } else { "2" })
            .env("PATH", "/nonexistent")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()?;
        let reader = BufReader::new(child.stdout.take().ok_or_else(bad)?);
        clients.push(Client(child, reader));
    }
    let profile = std::env::var_os("KWR_PROFILE").is_some();
    let (stop, rx) = std::sync::mpsc::channel::<()>();
    let ids = clients
        .iter()
        .map(|c| c.0.id().to_string())
        .collect::<Vec<_>>()
        .join(",");
    let monitor = profile.then(|| {
        std::thread::spawn(move || -> Result<u64> {
            let mut peak = 0;
            loop {
                let sample = Command::new("/bin/ps")
                    .args(["-o", "rss=", "-p", &ids])
                    .output()?;
                if !sample.status.success() {
                    return Err(bad());
                }
                let mut current = 0;
                for n in String::from_utf8_lossy(&sample.stdout).split_whitespace() {
                    current += n.parse::<u64>().map_err(|_| bad())?;
                }
                peak = peak.max(current);
                if !matches!(
                    rx.recv_timeout(std::time::Duration::from_millis(300)),
                    Err(std::sync::mpsc::RecvTimeoutError::Timeout)
                ) {
                    break;
                }
            }
            Ok(peak)
        })
    });
    for c in &mut clients {
        c.call(warm.first().ok_or_else(bad)?)?;
    }
    let mut rows = Vec::new();
    for start in (0..total).step_by(4) {
        if shared {
            let c = &mut clients[0];
            let input = c.0.stdin.as_mut().ok_or_else(bad)?;
            let begin = Instant::now();
            for i in 0..4 {
                let q = &labels[(start + i) % labels.len()];
                writeln!(
                    input,
                    "{}",
                    json!({"jsonrpc":"2.0","id":start+i,"method":"tools/call","params":{"name":"katala_search","arguments":{"query":q["query"].as_str().ok_or_else(bad)?}}})
                )?;
            }
            input.flush()?;
            let mut group = [None, None, None, None];
            for _ in 0..4 {
                let mut line = String::new();
                c.1.read_line(&mut line)?;
                let m: Value = serde_json::from_str(&line)?;
                let id = usize::try_from(m["id"].as_u64().ok_or_else(bad)?).map_err(|_| bad())?;
                let slot = group
                    .get_mut(id.checked_sub(start).ok_or_else(bad)?)
                    .ok_or_else(bad)?;
                if slot.is_some() {
                    return Err(bad());
                }
                *slot = Some(Client::parse(&labels[id % labels.len()], m, begin)?);
            }
            rows.extend(group.into_iter().flatten());
            continue;
        }
        let barrier = &Barrier::new(4);
        std::thread::scope(|scope| -> Result<()> {
            let batch = clients
                .iter_mut()
                .enumerate()
                .map(|(i, c)| {
                    let q = &labels[(start + i) % labels.len()];
                    scope.spawn(move || {
                        barrier.wait();
                        c.call(q)
                    })
                })
                .collect::<Vec<_>>();
            for task in batch {
                rows.push(task.join().map_err(|_| bad())??);
            }
            Ok(())
        })?;
    }
    if let Some(worker) = monitor {
        drop(stop);
        let peak = worker.join().map_err(|_| bad())??;
        let mut total = 0u64;
        for c in &clients {
            let out = Command::new("/bin/ps")
                .args(["-o", "rss=", "-p", &c.0.id().to_string()])
                .output()?;
            if !out.status.success() {
                return Err(bad());
            }
            total += String::from_utf8_lossy(&out.stdout)
                .trim()
                .parse::<u64>()
                .map_err(|_| bad())?;
        }
        let used = secondary_calls(&rows);
        eprintln!(
            "{}",
            json!({"sampled_peak_kib":peak.max(total),"final_rss_kib":total,"secondary_calls":used,"calls":rows.len()})
        );
    }
    serde_json::to_writer(std::io::stdout().lock(), &rows)?;
    Ok(())
}

fn secondary_calls(rows: &[Value]) -> Option<usize> {
    rows.iter()
        .map(|r| r["secondary_e5"].as_bool().map(usize::from))
        .sum()
}
#[test]
fn unknown_is_not_zero() {
    assert_eq!(secondary_calls(&[json!({})]), None);
    assert_eq!(secondary_calls(&[json!({"secondary_e5":false})]), Some(0));
}

/// Execute the same workload in both orders. Never pass the label file to the child.
fn compare(args: &[std::ffi::OsString]) -> Result<()> {
    let [base, trial, dir, workload @ ..] = args else {
        return Err(bad());
    };
    if workload.len() != 7 || std::fs::read(base)? == std::fs::read(trial)? {
        return Err(bad());
    }
    let root = std::path::Path::new(dir);
    std::fs::create_dir(root)?;
    for (name, bin, enabled) in [
        ("base", base, false),
        ("trial", trial, true),
        ("trial2", trial, true),
        ("base2", base, false),
    ] {
        let mut child = Command::new(std::env::current_exe()?);
        let switch = if std::env::var("KWR_COMPARE30").as_deref() == Ok("1") {
            "KWR_RANK30"
        } else {
            "KWR_RANK29"
        };
        child.arg(bin).args(workload).env_remove(switch);
        if enabled {
            child.env(switch, "1");
        }
        let status = child
            .stdout(File::create_new(root.join(format!("{name}.json")))?)
            .stderr(File::create_new(root.join(format!("{name}.profile")))?)
            .status()?;
        if !status.success() {
            return Err(std::io::Error::other(format!("{name} failed: {status}")));
        }
    }
    Ok(())
}
