// The Jarvis voice engine (Piper) needs Microsoft's C++ runtime, which many PCs don't have. The
// app carries the three DLLs from Visual Studio's redistributable folder (app-local deployment, as
// Microsoft allows) and puts them next to piper.exe. Release builds set NEBULA_REQUIRE_VCRT=1 so
// they fail rather than ship without them.
use std::path::{Path, PathBuf};

const DLLS: [&str; 3] = ["msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"];

fn crt_dir() -> Option<PathBuf> {
    let mut found = vec![];
    for pf in ["ProgramFiles", "ProgramFiles(x86)"] {
        let Ok(pf) = std::env::var(pf) else { continue };
        for year in ["2022", "2019"] {
            let Ok(eds) = std::fs::read_dir(Path::new(&pf).join("Microsoft Visual Studio").join(year)) else { continue };
            for ed in eds.flatten() {
                let Ok(vers) = std::fs::read_dir(ed.path().join(r"VC\Redist\MSVC")) else { continue };
                for v in vers.flatten() {
                    let Ok(crts) = std::fs::read_dir(v.path().join("x64")) else { continue };
                    for c in crts.flatten() {
                        let n = c.file_name().to_string_lossy().to_string();
                        if n.starts_with("Microsoft.VC") && n.ends_with(".CRT") && DLLS.iter().all(|d| c.path().join(d).is_file()) { found.push(c.path()); }
                    }
                }
            }
        }
    }
    found.sort(); // newest toolset folder last
    found.pop()
}

fn main() {
    println!("cargo::rustc-check-cfg=cfg(vcrt)");
    println!("cargo:rerun-if-env-changed=NEBULA_REQUIRE_VCRT");
    let out = PathBuf::from(std::env::var("OUT_DIR").unwrap());
    match crt_dir() {
        Some(d) => {
            for f in DLLS { std::fs::copy(d.join(f), out.join(f)).expect("copy C++ runtime"); }
            println!("cargo:rustc-cfg=vcrt");
            println!("cargo:warning=Bundling the C++ runtime for the voice from {}", d.display());
        }
        None if std::env::var("NEBULA_REQUIRE_VCRT").is_ok_and(|v| v == "1") => panic!("NEBULA_REQUIRE_VCRT=1 but Visual Studio's C++ redistributable folder wasn't found"),
        None => {}
    }
    tauri_build::build()
}
