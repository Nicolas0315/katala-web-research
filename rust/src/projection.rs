//! Fixed-size residual query adapter. The host retains embedding and retrieval.
use std::io::{self, Read, Write};
const N: usize = 1024;

fn project(weights: &[f32], query: &[f32]) -> Vec<f32> {
    let mut output = query.to_vec();
    for (row, &scale) in weights.chunks_exact(N).zip(query) {
        for (dst, &w) in output.iter_mut().zip(row) {
            *dst += w * scale * 0.35;
        }
    }
    let norm = output
        .iter()
        .map(|&v| f64::from(v).powi(2))
        .sum::<f64>()
        .sqrt()
        .max(1e-8);
    for value in &mut output {
        *value = (f64::from(*value) / norm) as f32;
    }
    output
}

fn floats(bytes: &[u8]) -> io::Result<Vec<f32>> {
    let values: Vec<_> = bytes
        .chunks_exact(4)
        .map(|x| f32::from_le_bytes([x[0], x[1], x[2], x[3]]))
        .collect();
    if !values.iter().all(|x| x.is_finite()) {
        return Err(io::Error::other("Non-finite projection input"));
    }
    Ok(values)
}

pub fn run(path: std::ffi::OsString) -> io::Result<()> {
    let file = std::fs::File::open(path)?;
    if file.metadata()?.len() != (N * N * 4) as u64 {
        return Err(io::Error::other("Wrong model size"));
    }
    let mut bytes = vec![0; N * N * 4];
    (&file).read_exact(&mut bytes)?;
    let weights = floats(&bytes)?;
    drop(bytes);
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    let mut block = [0; N * 4];
    while input.read(&mut block[..1])? != 0 {
        input.read_exact(&mut block[1..])?;
        let result = project(&weights, &floats(&block)?);
        if !result.iter().all(|x| x.is_finite()) {
            return Err(io::Error::other("Non-finite output"));
        }
        let encoded: Vec<u8> = result.into_iter().flat_map(f32::to_le_bytes).collect();
        output.write_all(&encoded)?;
        output.flush()?;
    }
    Ok(())
}
#[test]
fn projection_keeps_identity_and_orientation() {
    let mut w = vec![0.; N * N];
    w[1] = 2.;
    let mut x = vec![0.; N];
    x[0] = 1.;
    let y = project(&w, &x);
    assert!((y[1] / y[0] - 0.7).abs() < 1e-6);
    assert!((y[0].powi(2) + y[1].powi(2) - 1.).abs() < 1e-6);
    assert_eq!(project(&w, &vec![0.; N]), vec![0.; N]);
    assert!(floats(&f32::NAN.to_le_bytes()).is_err());
}
