//! Virtual Learn ST-07 candidate transport; only a thin vault-core adapter.
use std::fs::File;
use std::io::{self, Write};

use vault_core::codec::DecodeLimits;
use vault_core::{AdmissionLimits, SnapshotArchive};

#[cfg(unix)]
fn snapshot_file() -> io::Result<File> {
    use std::os::fd::AsFd;
    Ok(File::from(io::stdin().as_fd().try_clone_to_owned()?))
}

#[cfg(windows)]
fn snapshot_file() -> io::Result<File> {
    use std::os::windows::io::AsHandle;
    Ok(File::from(io::stdin().as_handle().try_clone_to_owned()?))
}

fn allowed(name: &str) -> bool {
    name == "manifest.json"
        || name.strip_prefix("assets/").is_some_and(|s| {
            s.len() == 64
                && s.bytes()
                    .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        })
}

fn run() -> Result<(), Box<dyn std::error::Error>> {
    let limits = AdmissionLimits {
        archive_bytes: 16 * 1024 * 1024,
        table_bytes: 1024 * 1024,
        parity_bytes: 2 * 1024 * 1024,
        files: 257,
        chunks: 4096,
        references: 8192,
        path_bytes: 71,
        file_bytes: 16 * 1024 * 1024,
        expanded_bytes: 64 * 1024 * 1024,
        decode: DecodeLimits {
            max_compressed: 2 * 1024 * 1024,
            max_output: 1024 * 1024,
            max_window_log: 20,
        },
    };
    let file = snapshot_file()?;
    if !file.metadata()?.is_file() {
        return Err("nonregular snapshot".into());
    }
    let mut archive = SnapshotArchive::open(file, limits)?;
    if !archive.files().iter().all(|f| allowed(&f.path)) {
        return Err("unsupported logical entry".into());
    }
    let mut args = std::env::args().skip(1);
    let mut out = io::stdout().lock();
    match args.next().as_deref() {
        Some("inventory") if args.next().is_none() => {
            for file in archive.files() {
                writeln!(out, "{}\t{}", file.path, file.size)?;
            }
        }
        Some("batch") if args.next().is_none() => {
            // Fixed header + bounded inventory followed by files in table order.
            // No caller-supplied path, no interactive protocol, one archive open.
            let mut inventory = Vec::new();
            for file in archive.files() {
                writeln!(&mut inventory, "{}\t{}", file.path, file.size)?;
            }
            if inventory.len() > 32768 {
                return Err("inventory too large".into());
            }
            out.write_all(b"VLB1")?;
            out.write_all(&(inventory.len() as u32).to_le_bytes())?;
            out.write_all(&inventory)?;
            for index in 0..archive.files().len() {
                archive.write_file_to(index, &mut out)?;
            }
        }
        Some("read") => {
            let name = args.next().ok_or("missing name")?;
            let size = args.next().ok_or("missing size")?.parse::<u64>()?;
            if args.next().is_some() || !allowed(&name) {
                return Err("invalid request".into());
            }
            let index = archive
                .files()
                .iter()
                .position(|f| f.path == name && f.size == size)
                .ok_or("entry mismatch")?;
            archive.write_file_to(index, &mut out)?;
        }
        _ => return Err("invalid command".into()),
    }
    out.flush()?;
    Ok(())
}

fn main() -> std::process::ExitCode {
    if run().is_err() {
        eprintln!("Virtual Learn snapshot refused");
        std::process::ExitCode::FAILURE
    } else {
        std::process::ExitCode::SUCCESS
    }
}
