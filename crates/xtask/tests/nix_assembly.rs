//! `cargo xtask assemble-nix`: the release a Nix build assembles from
//! prebuilt inputs is byte for byte the release `release::assemble` lays out
//! from the same files, and malformed inputs are refused before anything is
//! written.
use std::collections::BTreeMap;
use std::fs;
use std::path::Path;
use xtask::nix_assembly::run;
use xtask::release::{Assembly, assemble};

#[path = "support/release_fixture.rs"]
mod fixture;
use fixture::Dir;

/// The fixture assembly, with a Sophia workspace manifest for its version.
fn assembly(root: &Path) -> Assembly {
    let assembly = fixture::assembly(root);
    fs::write(
        assembly.sophia_tree.join("Cargo.toml"),
        "[workspace.package]\nversion = \"0.1.0\"\n",
    )
    .unwrap();
    assembly
}

fn arguments(a: &Assembly, out: &Path) -> Vec<String> {
    let path = |p: &Path| p.to_str().unwrap().to_owned();
    [
        ("out", path(out)),
        ("built-at-utc", a.built_at_utc.clone()),
        ("release-id", a.release_id.clone()),
        ("repo", path(&a.repo)),
        ("integration-commit", a.integration_commit.clone()),
        ("sophia-tree", path(&a.sophia_tree)),
        ("sophia-rev", a.sophia_rev.clone()),
        ("sophia", path(&a.binaries.sophia)),
        ("factotum", path(&a.binaries.factotum)),
        ("pam-helper", path(&a.binaries.pam_helper)),
        (
            "draw-raster",
            path(a.binaries.draw_raster.as_ref().unwrap()),
        ),
        ("xtask", path(&a.binaries.xtask)),
        ("preflight", path(&a.binaries.preflight)),
        ("hagia", path(&a.pair.hagia)),
        ("hagia-commit", a.pair.hagia_commit.clone()),
        ("narthex", path(&a.pair.narthex)),
        ("narthex-commit", a.pair.narthex_commit.clone()),
        ("profile", path(&a.pair.profile)),
        ("c-sdk", path(a.pair.hagia_c_sdk_manifest.parent().unwrap())),
        ("c-sdk-rev", a.pair.hagia_c_sdk_revision.clone()),
    ]
    .into_iter()
    .map(|(key, value)| format!("--{key}={value}"))
    .collect()
}

/// Every file under `root`, relative, with its bytes and mode.
fn contents(root: &Path) -> BTreeMap<String, (Vec<u8>, u32)> {
    use std::os::unix::fs::PermissionsExt;
    let mut files = BTreeMap::new();
    let mut pending = vec![root.to_path_buf()];
    while let Some(dir) = pending.pop() {
        for entry in fs::read_dir(&dir).unwrap() {
            let path = entry.unwrap().path();
            let meta = fs::symlink_metadata(&path).unwrap();
            if meta.is_dir() {
                pending.push(path);
            } else {
                let relative = path
                    .strip_prefix(root)
                    .unwrap()
                    .to_str()
                    .unwrap()
                    .to_owned();
                files.insert(
                    relative,
                    (fs::read(&path).unwrap(), meta.permissions().mode() & 0o7777),
                );
            }
        }
    }
    files
}

#[test]
fn a_nix_assembly_equals_the_direct_assembly() {
    let dir = Dir::new("nix-equal");
    let mut assembly = assembly(&dir.0);
    let nix_out = dir.0.join("nix-release");
    // Through an explicit interpreter, as in the Nix build sandbox.
    let mut args = arguments(&assembly, &nix_out);
    args.push("--verifier-interpreter=/bin/bash".to_owned());
    let lines = run(&args).unwrap();
    assert!(
        lines[0].starts_with("desktop_release status=packaged "),
        "{lines:?}"
    );
    assembly.out = dir.0.join("release");
    assemble(&assembly).unwrap();
    let (nix, packaged) = (contents(&nix_out), contents(&assembly.out));
    assert!(nix.contains_key("manifest") && nix.contains_key("SHA256SUMS"));
    assert_eq!(nix, packaged);
    // Session starts the raster helper from its own directory.
    assert_eq!(nix["target/release/sophia-draw-raster"].1, 0o755);
    let sums = String::from_utf8(nix["SHA256SUMS"].0.clone()).unwrap();
    assert!(sums.contains("  target/release/sophia-draw-raster\n"));
}

#[test]
fn ordinary_assembly_explicitly_omits_the_optional_helper() {
    let dir = Dir::new("no-draw");
    let a = assembly(&dir.0);
    let out = dir.0.join("ordinary");
    let mut args = arguments(&a, &out);
    let index = args
        .iter()
        .position(|arg| arg.starts_with("--draw-raster="))
        .unwrap();
    args[index] = format!("--draw-raster={}", a.binaries.factotum.display());
    assert!(run(&args).unwrap_err().contains("same Sophia output"));
    args[index] = "--draw-raster=none".into();
    assert!(run(&args).unwrap_err().contains("unexpected draw helper"));
    fs::remove_file(a.binaries.draw_raster.unwrap()).unwrap();
    run(&args).unwrap();
    assert!(!out.join("target/release/sophia-draw-raster").exists());
    assert!(
        !fs::read_to_string(out.join("SHA256SUMS"))
            .unwrap()
            .contains("sophia-draw-raster")
    );
}

#[test]
fn malformed_inputs_are_refused_before_any_output() {
    let dir = Dir::new("nix-refuse");
    let assembly = assembly(&dir.0);
    let out = dir.0.join("nix-release");
    let valid = arguments(&assembly, &out);
    let with = |key: &str, value: &str| -> Vec<String> {
        valid
            .iter()
            .map(|arg| {
                if arg.starts_with(&format!("--{key}=")) {
                    format!("--{key}={value}")
                } else {
                    arg.clone()
                }
            })
            .collect()
    };
    let cases: Vec<(Vec<String>, &str)> = vec![
        (
            with("sophia", "relative/sophia"),
            "--sophia must be absolute",
        ),
        (
            with("hagia", "/nonexistent/hagia"),
            "--hagia is not a regular file",
        ),
        (with("repo", "/nonexistent"), "--repo is not a directory"),
        (
            with("sophia-rev", "HEAD"),
            "--sophia-rev must be 40 lowercase hex",
        ),
        (
            with("c-sdk-rev", &"A".repeat(40)),
            "--c-sdk-rev must be 40 lowercase hex",
        ),
        (
            with("built-at-utc", "2026-10-04 00:00:00"),
            "--built-at-utc must be",
        ),
        (valid[1..].to_vec(), "--out is required"),
        (
            valid
                .iter()
                .filter(|arg| !arg.starts_with("--draw-raster="))
                .cloned()
                .collect(),
            "--draw-raster is required",
        ),
        (
            valid
                .iter()
                .cloned()
                .chain(["--verifier-interpreter=bash".to_owned()])
                .collect(),
            "--verifier-interpreter must be absolute",
        ),
        (with("release-id", "../escape"), "--release-id must be"),
        (
            valid
                .iter()
                .cloned()
                .chain(["--extra=1".to_owned()])
                .collect(),
            "unknown or empty option --extra",
        ),
    ];
    for (args, expected) in cases {
        let error = run(&args).unwrap_err();
        assert!(error.contains(expected), "{expected:?} not in {error:?}");
        assert!(!out.exists(), "output written for {expected:?}");
    }
    fs::create_dir(&out).unwrap();
    assert!(run(&valid).unwrap_err().contains("--out already exists"));
}

#[test]
fn a_c_sdk_snapshot_that_is_not_the_revision_leaves_no_release() {
    let dir = Dir::new("nix-sdk");
    let assembly = assembly(&dir.0);
    let out = dir.0.join("nix-release");
    let mut args = arguments(&assembly, &out);
    let other = "0123456789abcdef0123456789abcdef01234567";
    for arg in &mut args {
        if arg.starts_with("--c-sdk-rev=") {
            *arg = format!("--c-sdk-rev={other}");
        }
    }
    let error = run(&args).unwrap_err();
    assert!(error.contains("not the supplied"), "{error}");
    assert!(!out.exists());

    // A vendored file that differs from the snapshot's manifest.
    let sdk = assembly.pair.hagia_c_sdk_manifest.parent().unwrap();
    fs::write(sdk.join("source/src/client.c"), "changed").unwrap();
    assert!(run(&arguments(&assembly, &out)).is_err());
    assert!(!out.exists());
}

#[test]
fn extra_files_are_laid_out_and_sealed_and_bad_paths_are_refused() {
    use std::os::unix::fs::PermissionsExt;
    let dir = Dir::new("nix-extra");
    let assembly = assembly(&dir.0);
    let tool = dir.0.join("konche");
    let profile = dir.0.join("desktop.kdl");
    fs::write(&tool, "#!/bin/sh\nexit 0\n").unwrap();
    fs::set_permissions(&tool, fs::Permissions::from_mode(0o755)).unwrap();
    fs::write(&profile, "schema 1\n").unwrap();
    let out = dir.0.join("nix-release");
    let mut args = arguments(&assembly, &out);
    args.push("--verifier-interpreter=/bin/bash".to_owned());
    args.push(format!("--file=target/release/konche={}", tool.display()));
    args.push(format!(
        "--file=share/sophia-niltempus-desktop/desktop.kdl={}",
        profile.display()
    ));
    for arg in &mut args {
        if arg.starts_with("--release-id=") {
            *arg = "--release-id=niltempus-0123456789abcdef0123".to_owned();
        }
    }
    let lines = run(&args).unwrap();
    assert!(
        lines[0].contains(" release_id=niltempus-0123456789abcdef0123 "),
        "{lines:?}"
    );
    let files = contents(&out);
    let manifest = String::from_utf8(files["manifest"].0.clone()).unwrap();
    assert!(manifest.contains("\nrelease_id=niltempus-0123456789abcdef0123\n"));
    assert_eq!(files["target/release/konche"].1, 0o755);
    assert_eq!(files["share/sophia-niltempus-desktop/desktop.kdl"].1, 0o644);
    let sums = String::from_utf8(files["SHA256SUMS"].0.clone()).unwrap();
    assert!(sums.contains("  target/release/konche\n"));
    assert!(sums.contains("  share/sophia-niltempus-desktop/desktop.kdl\n"));

    for (dest, expected) in [
        ("/etc/evil", "must be relative"),
        ("../evil", "must be relative"),
        ("target/release/sophia", "already laid out"),
    ] {
        let out = dir.0.join(format!("bad-{}", dest.replace('/', "_")));
        let mut args = arguments(&assembly, &out);
        args.push("--verifier-interpreter=/bin/bash".to_owned());
        args.push(format!("--file={dest}={}", tool.display()));
        let error = run(&args).unwrap_err();
        assert!(error.contains(expected), "{dest}: {error}");
        assert!(!out.exists(), "partial release left for {dest}");
    }
}
