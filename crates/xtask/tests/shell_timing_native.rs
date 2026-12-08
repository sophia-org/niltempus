use sha2::{Digest, Sha256};
use std::{collections::BTreeMap, fs, os::unix::fs::PermissionsExt, path::PathBuf};
use xtask::shell_timing_native::{Artifact, Request, Source, split_capture, validate};

struct Fixture {
    root: PathBuf,
    request: Request,
}
impl Fixture {
    fn new(name: &str, wire: &str) -> Self {
        let root =
            std::env::temp_dir().join(format!("native-timing-{}-{name}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let mut this = Self {
            root: root.clone(),
            request: Request {
                sophia_source: Source {
                    path: root.clone(),
                    commit: "a".repeat(40),
                },
                integration_source: Source {
                    path: root,
                    commit: "b".repeat(40),
                },
                artifacts: BTreeMap::new(),
                tty: "/dev/tty4".into(),
                display: 94,
                input_seat: "seat0".into(),
                runtime_ms: 60_000,
                wire: wire.into(),
                source: xtask::shell_timing::ImageSource::Bytes,
                output: 1,
                frames: 3,
                mode_millihz: 60_000,
                instrumentation: "none".into(),
                environment_readback: false,
                external_timing: None,
                reference_workload: None,
                producer: xtask::shell_timing_native::ProducerKind::Cpu,
                managed_destination_reuse: false,
                retire_on_present: false,
                frame_transactions: false,
                frame_terminal_only: false,
                frame_lean: false,
            },
        };
        // These fixtures are hashed only. None may be executed by validation.
        for key in [
            "sophia",
            "peer",
            "wm",
            "factotum",
            "pam-helper",
            "preflight",
            "runner",
        ] {
            this.put(key, b"must not execute", true);
        }
        this.put("core", b"schema 2\n", false);
        this.put(
            "peer-config",
            format!(r#"{{"wire":"{wire}","output":1,"frames":3,"height":24,"hold_msec":60000}}"#)
                .as_bytes(),
            false,
        );
        let transport = if wire == "files" {
            "9p2000.L"
        } else {
            "comparison-ipc"
        };
        let profile = format!(
            r#"schema 1
session {{
    shell-component "timing" "bar" {{ executable "{}"; config "{}"; transport "{transport}"; gpu "denied"; }}
    startup
}}
"#,
            this.request.artifacts["peer"].path.display(),
            this.request.artifacts["peer-config"].path.display()
        );
        this.put("profile", profile.as_bytes(), false);
        this
    }
    fn put(&mut self, key: &str, bytes: &[u8], executable: bool) {
        let path = self.root.join(key);
        fs::write(&path, bytes).unwrap();
        fs::set_permissions(
            &path,
            fs::Permissions::from_mode(if executable { 0o700 } else { 0o600 }),
        )
        .unwrap();
        self.request.artifacts.insert(
            key.into(),
            Artifact {
                path,
                sha256: format!("{:x}", Sha256::digest(bytes)),
            },
        );
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.root).unwrap();
    }
}

#[test]
fn capture_preserves_failed_client_records_and_refuses_interleaved_or_partial_writes() {
    let client = "{\"schema\":1,\"event\":\"failed\",\"error\":\"timeout\"}\n";
    let native = "sophia_shell_native_completion schema=1\n";
    let (actual, host) = split_capture(&format!(
        "unrelated host record\n{client}2026 INFO target: {native}"
    ))
    .unwrap();
    assert_eq!(actual, client);
    assert_eq!(host, native);
    assert!(xtask::shell_timing::collect(&actual, 1).is_err());
    for invalid in [
        format!("{client}{native}").trim_end().to_owned(),
        format!("{{\"schema\":1HOST_INTERLEAVED\n{native}"),
        client.into(),
        native.into(),
    ] {
        assert!(split_capture(&invalid).is_err());
    }
}

#[test]
fn capture_accepts_profile_volume_but_keeps_record_bounds() {
    let evidence = "{\"schema\":1,\"event\":\"failed\",\"error\":\"timeout\"}\nsophia_shell_native_completion schema=1\n";
    let profile = "sophia_comparator_profile schema=1 phase=owner\n";
    let capture = format!("{}{evidence}", profile.repeat(180_000));
    let (client, host) = split_capture(&capture).unwrap();
    assert_eq!(client.lines().count(), 1);
    assert_eq!(host, "sophia_shell_native_completion schema=1\n");
    assert!(split_capture(&format!("{}{evidence}", profile.repeat(500_000))).is_err());
    assert!(split_capture(&format!("{}\n{evidence}", "x".repeat(65537))).is_err());
}

#[test]
fn environment_capture_preserves_unknown_and_duplicate_records_for_validation() {
    use xtask::shell_timing_native::environment_capture;
    let output = "sophia_shell_environment_output schema=1\n";
    let unavailable = "sophia_shell_environment_unavailable schema=1\n";
    let json = "{\"error\":\"sophia_shell_environment_output schema=1\"}\n";
    let text = format!("2026 INFO host: {output}{json}2026 WARN host: {unavailable}{output}");
    assert_eq!(
        environment_capture(&text).unwrap(),
        format!("{output}{unavailable}{output}")
    );
    assert!(environment_capture(json).is_err());
    assert!(environment_capture(output.trim_end()).is_err());
    assert!(environment_capture(&format!("{}\n{output}", "x".repeat(65537))).is_err());
}

#[test]
fn environment_observation_is_explicit_in_the_frozen_host_arguments() {
    let mut f = Fixture::new("environment-argv", "files");
    let original = validate(&f.request).unwrap();
    assert!(
        !original
            .iter()
            .any(|arg| arg == "--output-environment-readback")
    );
    f.request.environment_readback = true;
    let observed = validate(&f.request).unwrap();
    assert_eq!(&observed[..original.len()], original);
    assert_eq!(observed.last().unwrap(), "--output-environment-readback");
    let mut legacy = serde_json::to_value(&f.request).unwrap();
    legacy
        .as_object_mut()
        .unwrap()
        .remove("environment_readback");
    let legacy: Request = serde_json::from_value(legacy).unwrap();
    assert!(!legacy.environment_readback);
    assert_eq!(validate(&legacy).unwrap(), original);
}

#[test]
fn instrumentation_modes_are_explicit_and_bounded() {
    for mode in ["rust-global", "cpu-only", "profile", "progress"] {
        let mut f = Fixture::new(mode, "files");
        f.request.instrumentation = mode.into();
        assert!(validate(&f.request).is_ok());
        f.request.runtime_ms = 60_001;
        assert!(validate(&f.request).is_err());
    }
    let mut f = Fixture::new("invalid-mode", "files");
    f.request.instrumentation = "unknown".into();
    assert!(validate(&f.request).is_err());
}

#[test]
fn capture_profiling_requires_matching_peer_and_gpu_binding() {
    use xtask::shell_timing::ImageSource;
    use xtask::shell_timing_native::ProducerKind;
    let mut f = Fixture::new("capture-profile", "files");
    f.request.source = ImageSource::OwnedRing;
    f.request.producer = ProducerKind::Gpu;
    f.request.frames = 2120;
    f.request.environment_readback = true;
    f.request.instrumentation = "capture-profile".into();
    let profile = fs::read_to_string(&f.request.artifacts["profile"].path).unwrap();
    f.put(
        "profile",
        profile
            .replace("gpu \"denied\"", "gpu \"direct\"")
            .as_bytes(),
        false,
    );
    let mut config = serde_json::json!({"wire":"files","source":"owned_ring","output":1,
        "frames":2120,"height":24,"hold_msec":60000,"ring_slots":2,"capture_profile":true});
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_ok());
    f.request.instrumentation = "none".into();
    assert!(validate(&f.request).is_err());
    f.request.instrumentation = "capture-profile".into();
    f.request.producer = ProducerKind::Cpu;
    assert!(validate(&f.request).is_err());
    f.request.producer = ProducerKind::Gpu;
    config["capture_profile"] = false.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err());
    config["capture_profile"] = true.into();
    config["height"] = 512.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err());
    config["height"] = 24.into();
    config["source"] = "dma_buf".into();
    config.as_object_mut().unwrap().remove("ring_slots");
    f.request.source = ImageSource::DmaBuf;
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_ok());
}

#[test]
fn dma_reuse_is_an_explicit_dma_only_diagnostic() {
    use xtask::shell_timing::ImageSource;
    use xtask::shell_timing_native::ProducerKind;
    let mut f = Fixture::new("dma-reuse", "files");
    f.request.source = ImageSource::DmaBuf;
    f.request.producer = ProducerKind::Gpu;
    f.request.frames = 2120;
    f.request.environment_readback = true;
    f.request.instrumentation = "capture-profile".into();
    let profile = fs::read_to_string(&f.request.artifacts["profile"].path).unwrap();
    f.put(
        "profile",
        profile
            .replace("gpu \"denied\"", "gpu \"direct\"")
            .as_bytes(),
        false,
    );
    let mut config = serde_json::json!({"wire":"files","source":"dma_buf","output":1,
        "frames":2120,"height":24,"hold_msec":60000,"capture_profile":true,"dma_reuse":true});
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_ok());
    for value in [serde_json::Value::Null, 1.into(), "true".into()] {
        let mut bad = config.clone();
        bad["dma_reuse"] = value;
        f.put("peer-config", bad.to_string().as_bytes(), false);
        assert!(validate(&f.request).is_err());
    }
    f.request.instrumentation = "none".into();
    config["capture_profile"] = false.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(
        validate(&f.request).is_err(),
        "reuse escaped diagnostic mode"
    );
    config["dma_reuse"] = false.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(
        validate(&f.request).is_ok(),
        "explicit fresh DMA remains valid"
    );
    f.request.source = ImageSource::OwnedRing;
    config["source"] = "owned_ring".into();
    config["ring_slots"] = 2.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(
        validate(&f.request).is_err(),
        "ring accepted a DMA-only key"
    );
    config.as_object_mut().unwrap().remove("dma_reuse");
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_ok());
}

#[test]
fn managed_destination_reuse_is_an_explicit_capture_profile_dma_argument() {
    use xtask::shell_timing::ImageSource;
    use xtask::shell_timing_native::ProducerKind;
    const FLAG: &str = "--experimental-shell-capture-destination-reuse";
    let mut f = Fixture::new("destination-reuse", "files");
    f.request.source = ImageSource::DmaBuf;
    f.request.producer = ProducerKind::Gpu;
    f.request.frames = 2120;
    f.request.environment_readback = true;
    f.request.instrumentation = "capture-profile".into();
    let profile = fs::read_to_string(&f.request.artifacts["profile"].path).unwrap();
    f.put(
        "profile",
        profile
            .replace("gpu \"denied\"", "gpu \"direct\"")
            .as_bytes(),
        false,
    );
    let mut config = serde_json::json!({"wire":"files","source":"dma_buf","output":1,
        "frames":2120,"height":24,"hold_msec":60000,"capture_profile":true,"dma_reuse":true});
    f.put("peer-config", config.to_string().as_bytes(), false);
    let source_only = validate(&f.request).unwrap();
    assert!(!source_only.iter().any(|arg| arg == FLAG));
    let json = serde_json::to_value(&f.request).unwrap();
    assert!(json.get("managed_destination_reuse").is_none());
    f.request.managed_destination_reuse = true;
    let both = validate(&f.request).unwrap();
    assert_eq!(&both[..source_only.len()], source_only);
    assert_eq!(both.last().unwrap(), FLAG);
    let json = serde_json::to_value(&f.request).unwrap();
    assert_eq!(json["managed_destination_reuse"], true);
    let legacy: Request = serde_json::from_value(serde_json::json!({
        "sophia_source": json["sophia_source"], "integration_source": json["integration_source"],
        "artifacts": json["artifacts"], "tty": "/dev/tty4", "display": 94, "input_seat": "seat0",
        "runtime_ms": 60000, "wire": "files", "output": 1, "frames": 3, "mode_millihz": 60000,
        "instrumentation": "none"
    }))
    .unwrap();
    assert!(!legacy.managed_destination_reuse);
    for value in [false.into(), serde_json::Value::Null] {
        config["dma_reuse"] = value;
        f.put("peer-config", config.to_string().as_bytes(), false);
        assert!(
            validate(&f.request).is_err(),
            "destination reuse without source reuse"
        );
    }
    config.as_object_mut().unwrap().remove("dma_reuse");
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err());
    config["dma_reuse"] = true.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_ok());
    f.request.instrumentation = "none".into();
    config["capture_profile"] = false.into();
    config["dma_reuse"] = false.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(
        validate(&f.request).is_err(),
        "reuse escaped diagnostic mode"
    );
    f.request.managed_destination_reuse = false;
    assert!(validate(&f.request).is_ok());
    f.request.managed_destination_reuse = true;
    f.request.instrumentation = "capture-profile".into();
    f.request.source = ImageSource::OwnedRing;
    config["source"] = "owned_ring".into();
    config["ring_slots"] = 2.into();
    config["capture_profile"] = true.into();
    config.as_object_mut().unwrap().remove("dma_reuse");
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(
        validate(&f.request).is_err(),
        "ring accepted destination reuse"
    );
    f.request.managed_destination_reuse = false;
    assert!(validate(&f.request).is_ok());
}

#[test]
fn sealed_preparation_requires_matching_files_source_without_running_artifacts() {
    use xtask::shell_timing::ImageSource;
    let mut f = Fixture::new("sealed", "files");
    f.request.source = ImageSource::Isb;
    assert!(validate(&f.request).is_err());
    f.put("peer-config", br#"{"wire":"files","source":"sealed","output":1,"frames":3,"height":24,"hold_msec":60000}"#, false);
    assert!(validate(&f.request).is_err());
    let config = serde_json::json!({
        "wire":"files", "source":"sealed", "output":1, "frames":3,
        "height":24, "hold_msec":60000,
        "image": { "max_resource_bytes":4194304, "max_width":4096,
            "max_height":4096, "max_admitted_outputs":8,
            "transfer_slots":4, "transfer_timeout_ms":2000 }
    });
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_ok());
    for key in [
        "max_resource_bytes",
        "max_width",
        "max_height",
        "max_admitted_outputs",
        "transfer_slots",
        "transfer_timeout_ms",
    ] {
        for value in [
            serde_json::Value::Null,
            serde_json::json!(0),
            serde_json::json!(-1),
        ] {
            let mut bad = config.clone();
            bad["image"][key] = value;
            f.put("peer-config", bad.to_string().as_bytes(), false);
            assert!(validate(&f.request).is_err(), "accepted invalid {key}");
        }
        let mut bad = config.clone();
        bad["image"].as_object_mut().unwrap().remove(key);
        f.put("peer-config", bad.to_string().as_bytes(), false);
        assert!(validate(&f.request).is_err(), "accepted missing {key}");
    }
    let mut bad = config.clone();
    bad["image"]["extra"] = serde_json::json!(1);
    f.put("peer-config", bad.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err());
    bad = config.clone();
    bad["image"]["transfer_slots"] = serde_json::json!(u64::from(u32::MAX) + 1);
    f.put("peer-config", bad.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err());
    f.put("peer-config", config.to_string().as_bytes(), false);
    f.request.source = ImageSource::Bytes;
    assert!(validate(&f.request).is_err());
    bad = config.clone();
    bad["source"] = serde_json::json!("bytes");
    f.put("peer-config", bad.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err());
    f.request.source = ImageSource::Isb;
    f.request.wire = "ipc".into();
    f.put(
        "peer-config",
        br#"{"wire":"ipc","source":"sealed","output":1,"frames":3,"height":24,"hold_msec":60000}"#,
        false,
    );
    assert!(validate(&f.request).is_err());
}

#[test]
fn dma_buf_preparation_requires_files_fresh_direct_and_no_image_bounds() {
    use xtask::shell_timing::ImageSource;
    use xtask::shell_timing_native::ProducerKind;
    let mut f = Fixture::new("dma", "files");
    f.request.source = ImageSource::DmaBuf;
    f.request.producer = ProducerKind::Gpu;
    // The profile must grant the GPU directly for a DMA peer.
    let profile = fs::read_to_string(f.request.artifacts["profile"].path.clone()).unwrap();
    f.put(
        "profile",
        profile
            .replace("gpu \"denied\"", "gpu \"direct\"")
            .as_bytes(),
        false,
    );
    let good = serde_json::json!({
        "wire":"files", "source":"dma_buf", "output":1, "frames":3,
        "height":24, "hold_msec":60000
    });
    f.put("peer-config", good.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_ok());
    for (key, value) in [
        (
            "image",
            serde_json::json!({ "max_resource_bytes":4194304, "max_width":4096,
            "max_height":4096, "max_admitted_outputs":8,
            "transfer_slots":4, "transfer_timeout_ms":2000 }),
        ),
        ("probe_bytes", serde_json::json!(4194304)),
        ("ring_slots", serde_json::json!(2)),
        ("interval_msec", serde_json::json!(250)),
        ("workload", serde_json::json!("retained")),
        ("retained_resources", serde_json::json!(2)),
    ] {
        let mut bad = good.clone();
        bad[key] = value;
        f.put("peer-config", bad.to_string().as_bytes(), false);
        assert!(
            validate(&f.request).is_err(),
            "accepted dma config with {key}"
        );
    }
    f.put("peer-config", good.to_string().as_bytes(), false);
    f.request.source = ImageSource::Isb;
    assert!(validate(&f.request).is_err());
    f.request.source = ImageSource::DmaBuf;
    f.request.wire = "ipc".into();
    f.put(
        "peer-config",
        br#"{"wire":"ipc","source":"dma_buf","output":1,"frames":3,"height":24,"hold_msec":60000}"#,
        false,
    );
    assert!(validate(&f.request).is_err());
}

#[test]
fn producer_binding_controls_the_gpu_grant_for_every_source() {
    use xtask::shell_timing::ImageSource;
    use xtask::shell_timing_native::ProducerKind;
    // DMA without the GPU binding is refused before any profile check.
    let mut f = Fixture::new("binding-dma-cpu", "files");
    f.request.source = ImageSource::DmaBuf;
    f.put(
        "peer-config",
        br#"{"wire":"files","source":"dma_buf","output":1,"frames":3,"height":24,"hold_msec":60000}"#,
        false,
    );
    assert!(validate(&f.request).is_err());
    // GPU binding with a denied profile is refused for sealed (S)...
    let mut f = Fixture::new("binding-sealed", "files");
    f.request.source = ImageSource::Isb;
    f.request.producer = ProducerKind::Gpu;
    let config = serde_json::json!({
        "wire":"files", "source":"sealed", "output":1, "frames":3,
        "height":24, "hold_msec":60000,
        "image": { "max_resource_bytes":4194304, "max_width":4096,
            "max_height":4096, "max_admitted_outputs":8,
            "transfer_slots":4, "transfer_timeout_ms":2000 }
    });
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err());
    let profile = fs::read_to_string(f.request.artifacts["profile"].path.clone()).unwrap();
    f.put(
        "profile",
        profile
            .replace("gpu \"denied\"", "gpu \"direct\"")
            .as_bytes(),
        false,
    );
    assert!(validate(&f.request).is_ok());
    // ...and for the IPC bytes arm (I) as well.
    let mut f = Fixture::new("binding-ipc", "ipc");
    f.request.producer = ProducerKind::Gpu;
    assert!(validate(&f.request).is_err());
    let profile = fs::read_to_string(f.request.artifacts["profile"].path.clone()).unwrap();
    f.put(
        "profile",
        profile
            .replace("gpu \"denied\"", "gpu \"direct\"")
            .as_bytes(),
        false,
    );
    assert!(validate(&f.request).is_ok());
    // The SDK owned-ring arm (R) uses the same GPU grant as DMA.
    let mut f = Fixture::new("binding-ring", "files");
    f.request.source = ImageSource::OwnedRing;
    f.request.producer = ProducerKind::Gpu;
    f.put("peer-config", br#"{"wire":"files","source":"owned_ring","output":1,"frames":3,"height":24,"hold_msec":60000,"ring_slots":2}"#, false);
    assert!(validate(&f.request).is_err());
    let profile = fs::read_to_string(f.request.artifacts["profile"].path.clone()).unwrap();
    f.put(
        "profile",
        profile
            .replace("gpu \"denied\"", "gpu \"direct\"")
            .as_bytes(),
        false,
    );
    assert!(validate(&f.request).is_ok());
    // Historical default: CPU binding with a direct profile is refused.
    let mut f = Fixture::new("binding-cpu-direct", "files");
    let profile = fs::read_to_string(f.request.artifacts["profile"].path.clone()).unwrap();
    f.put(
        "profile",
        profile
            .replace("gpu \"denied\"", "gpu \"direct\"")
            .as_bytes(),
        false,
    );
    assert!(validate(&f.request).is_err());
}

#[test]
fn external_timing_requires_matching_interval_and_a_complete_idle_hold() {
    use xtask::shell_timing::ImageSource;
    use xtask::shell_timing_native::ExternalTiming;
    let mut f = Fixture::new("external-timing", "files");
    f.request.source = ImageSource::Isb;
    let mut config = serde_json::json!({
        "wire":"files", "source":"sealed", "output":1, "frames":3,
        "height":24, "hold_msec":60000, "interval_msec":250,
        "image": { "max_resource_bytes":4194304, "max_width":4096,
            "max_height":4096, "max_admitted_outputs":8,
            "transfer_slots":4, "transfer_timeout_ms":2000 }
    });
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err()); // no accidental old fresh plan
    f.request.external_timing = Some(ExternalTiming::Bursty {
        interval_msec: 250,
        warmup: 1,
    });
    assert!(validate(&f.request).is_ok());
    for interval in [
        serde_json::json!(0),
        serde_json::json!(251),
        serde_json::Value::Null,
    ] {
        let mut bad = config.clone();
        bad["interval_msec"] = interval;
        f.put("peer-config", bad.to_string().as_bytes(), false);
        assert!(validate(&f.request).is_err());
    }
    f.put("peer-config", config.to_string().as_bytes(), false);
    f.request.external_timing = Some(ExternalTiming::Bursty {
        interval_msec: 250,
        warmup: 3,
    });
    assert!(validate(&f.request).is_err());
    f.request.external_timing = Some(ExternalTiming::Idle { seconds: 60 });
    f.request.frames = 1;
    config["frames"] = 1.into();
    config.as_object_mut().unwrap().remove("interval_msec");
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err()); // 60s hold cannot cover +2..+62s
    f.request.runtime_ms = 90_000;
    config["hold_msec"] = 90_000.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_ok());
    f.request.instrumentation = "cpu-only".into();
    assert!(validate(&f.request).is_err());
}

#[test]
fn retained_peer_config_requires_files_sealed_and_an_explicit_pool() {
    use xtask::shell_timing::ImageSource;
    let mut f = Fixture::new("retained-config", "files");
    f.request.source = ImageSource::Isb;
    let config = |extra: &str| {
        format!(
            r#"{{"wire":"files","source":"sealed","output":1,"frames":3,"height":24,"hold_msec":60000,"image":{{"max_resource_bytes":1,"max_width":1,"max_height":1,"max_admitted_outputs":1,"transfer_slots":1,"transfer_timeout_ms":1}}{extra}}}"#
        )
    };
    for (extra, valid) in [
        (r#","workload":"retained","retained_resources":2"#, true),
        (r#","workload":"retained","retained_resources":8"#, true),
        (r#","workload":"fresh""#, true),
        ("", true),
        (r#","workload":"retained""#, false),
        (r#","workload":"retained","retained_resources":1"#, false),
        (r#","workload":"retained","retained_resources":9"#, false),
        (r#","workload":"retained","retained_resources":0"#, false),
        (r#","retained_resources":4"#, false),
        (r#","workload":"fresh","retained_resources":4"#, false),
        (r#","workload":"unknown","retained_resources":4"#, false),
        // Explicit nulls are not absence (peer retained::parse parity).
        (r#","workload":null"#, false),
        (r#","retained_resources":null"#, false),
        (r#","workload":"retained","retained_resources":null"#, false),
        (r#","workload":"retained","retained_resources":4.5"#, false),
    ] {
        f.put("peer-config", config(extra).as_bytes(), false);
        assert_eq!(validate(&f.request).is_ok(), valid, "config {extra}");
    }
    // Retained over bytes or ipc is refused even with a valid pool.
    f.request.source = ImageSource::Bytes;
    f.put(
        "peer-config",
        config(r#","workload":"retained","retained_resources":4"#)
            .replace("sealed", "bytes")
            .as_bytes(),
        false,
    );
    assert!(validate(&f.request).is_err());
}

#[test]
fn owned_ring_plan_requires_explicit_slots_and_refuses_unsupported_workloads() {
    use xtask::shell_timing::ImageSource;
    let mut f = Fixture::new("ring-config", "files");
    f.request.source = ImageSource::OwnedRing;
    let base = serde_json::json!({"wire":"files","source":"owned_ring","output":1,
        "frames":3,"height":24,"hold_msec":60000,"ring_slots":2});
    f.put("peer-config", base.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_ok());
    for (key, value) in [
        ("ring_slots", serde_json::json!(1)),
        ("ring_slots", serde_json::json!(5)),
        ("ring_slots", serde_json::Value::Null),
        ("workload", serde_json::json!("retained")),
        ("interval_msec", serde_json::json!(250)),
        ("probe_bytes", serde_json::json!(4194304)),
        (
            "image",
            serde_json::json!({"max_resource_bytes":1,"max_width":1,"max_height":1,
            "max_admitted_outputs":1,"transfer_slots":1,"transfer_timeout_ms":1}),
        ),
    ] {
        let mut config = base.clone();
        config[key] = value;
        f.put("peer-config", config.to_string().as_bytes(), false);
        assert!(validate(&f.request).is_err(), "accepted {config}");
    }
    let mut config = base.clone();
    config["workload"] = "retained".into();
    config["retained_resources"] = 8.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_ok());
    config["interval_msec"] = 250.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err());
    let mut config = base.clone();
    config.as_object_mut().unwrap().remove("ring_slots");
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err());
    f.put("peer-config", base.to_string().as_bytes(), false);
    f.request.instrumentation = "cpu-only".into();
    assert!(validate(&f.request).is_err());
    f.request.instrumentation = "none".into();
    f.request.source = ImageSource::Bytes;
    config = base;
    config["source"] = "bytes".into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err());
}

#[test]
fn demand_with_retire_is_recognized_only_on_the_reporting_cpu_ring_peer() {
    use xtask::shell_timing::ImageSource;
    let mut f = Fixture::new("ring-demand", "files");
    f.request.source = ImageSource::OwnedRing;
    let base = serde_json::json!({"wire":"files","source":"owned_ring","output":1,
        "frames":3,"height":24,"hold_msec":60000,"ring_slots":2,
        "producer":"cpu","retire_on_present":false});
    f.put("peer-config", base.to_string().as_bytes(), false);
    let plain = validate(&f.request);
    for queued in [true, false] {
        let mut config = base.clone();
        config["demand_with_retire"] = queued.into();
        f.put("peer-config", config.to_string().as_bytes(), false);
        // The key changes nothing the plain reporting peer was held to.
        assert_eq!(validate(&f.request).is_ok(), plain.is_ok(), "{config}");
        for (key, value) in [
            ("producer", serde_json::json!("gpu")),
            ("retire_on_present", serde_json::json!(true)),
            ("interval_msec", serde_json::json!(250)),
            ("demand_with_retire", serde_json::Value::Null),
        ] {
            let mut bad = config.clone();
            bad[key] = value;
            f.put("peer-config", bad.to_string().as_bytes(), false);
            assert!(validate(&f.request).is_err(), "accepted {bad}");
        }
        for key in ["producer", "retire_on_present"] {
            let mut bad = config.clone();
            bad.as_object_mut().unwrap().remove(key);
            f.put("peer-config", bad.to_string().as_bytes(), false);
            assert!(validate(&f.request).is_err(), "accepted {bad}");
        }
    }
}

#[test]
fn owned_ring_accepts_external_idle_and_bursty_timing_only_with_matching_plans() {
    use xtask::shell_timing::ImageSource;
    use xtask::shell_timing_native::ExternalTiming;
    let mut f = Fixture::new("ring-external", "files");
    f.request.source = ImageSource::OwnedRing;
    let mut config = serde_json::json!({"wire":"files","source":"owned_ring","output":1,
        "frames":3,"height":24,"hold_msec":60000,"ring_slots":2,"interval_msec":250});
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err()); // a paced peer needs a paced plan
    f.request.external_timing = Some(ExternalTiming::Bursty {
        interval_msec: 250,
        warmup: 1,
    });
    assert!(validate(&f.request).is_ok());
    for (key, value) in [
        ("interval_msec", serde_json::json!(251)),
        ("height", serde_json::json!(23)),
        ("workload", serde_json::json!("retained")),
    ] {
        let mut bad = config.clone();
        bad[key] = value;
        f.put("peer-config", bad.to_string().as_bytes(), false);
        assert!(validate(&f.request).is_err(), "accepted {bad}");
    }
    f.request.external_timing = Some(ExternalTiming::Idle { seconds: 60 });
    f.request.frames = 1;
    f.request.runtime_ms = 90_000;
    config["frames"] = 1.into();
    config["hold_msec"] = 90_000.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err()); // idle declares no interval
    config.as_object_mut().unwrap().remove("interval_msec");
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_ok());
    f.request.instrumentation = "cpu-only".into();
    assert!(validate(&f.request).is_err());
}

#[test]
fn captured_source_cannot_be_substituted_after_preparation() {
    use xtask::shell_timing::{ImageSource, Journal, WorkloadMode};
    use xtask::shell_timing_native::validate_captured_workload;
    let mut f = Fixture::new("capture-source", "files");
    f.request.source = ImageSource::Isb;
    // Parsing and native-custody joins have their own complete-journal controls.
    // This guard binds the parsed arm to the prepared request.
    let mut metrics = Journal {
        ring: None,
        draw: None,
        frame: None,
        schema: 2,
        wire: "files".into(),
        source: ImageSource::Bytes,
        probe_bytes: 0,
        workload: WorkloadMode::Fresh,
        retained_resources: None,
        interval_msec: None,
        offers: vec![],
        uploads: vec![],
        permits: vec![],
        terminal_usec: vec![],
        placements: vec![],
        live_resources: vec![],
        retire_counters: None,
    };
    let fresh = |m: &Journal, probe: u64| {
        validate_captured_workload(m, &f.request, probe, WorkloadMode::Fresh, None)
    };
    assert!(fresh(&metrics, 0).is_err());
    metrics.source = ImageSource::Isb;
    assert!(fresh(&metrics, 0).is_ok());
    metrics.wire = "ipc".into();
    assert!(fresh(&metrics, 0).is_err());
    metrics.wire = "files".into();
    assert!(fresh(&metrics, 4194304).is_err());
    // A retained journal matches only a retained plan with the exact pool.
    metrics.schema = 3;
    metrics.workload = WorkloadMode::Retained;
    metrics.retained_resources = Some(4);
    assert!(fresh(&metrics, 0).is_err());
    assert!(
        validate_captured_workload(&metrics, &f.request, 0, WorkloadMode::Retained, Some(4))
            .is_ok()
    );
    assert!(
        validate_captured_workload(&metrics, &f.request, 0, WorkloadMode::Retained, Some(3))
            .is_err()
    );
    assert!(
        validate_captured_workload(&metrics, &f.request, 0, WorkloadMode::Retained, None).is_err()
    );
    assert!(
        validate_captured_workload(&metrics, &f.request, 0, WorkloadMode::Fresh, Some(4)).is_err()
    );
    metrics.workload = WorkloadMode::Fresh;
    metrics.retained_resources = None;
    metrics.interval_msec = Some(250);
    assert!(
        validate_captured_workload(&metrics, &f.request, 0, WorkloadMode::Fresh, None).is_err()
    );
    f.request.external_timing = Some(xtask::shell_timing_native::ExternalTiming::Bursty {
        interval_msec: 250,
        warmup: 1,
    });
    assert!(validate_captured_workload(&metrics, &f.request, 0, WorkloadMode::Fresh, None).is_ok());
    metrics.interval_msec = Some(251);
    assert!(
        validate_captured_workload(&metrics, &f.request, 0, WorkloadMode::Fresh, None).is_err()
    );
}

#[test]
fn both_wires_bind_exact_workload_without_executing_artifacts() {
    for wire in ["files", "ipc"] {
        let f = Fixture::new(wire, wire);
        let args = validate(&f.request).unwrap();
        assert_eq!(args.len(), 13);
        assert_eq!(
            args[0],
            f.request.artifacts["sophia"].path.to_str().unwrap()
        );
        assert!(args.contains(&"--max-runtime-ms=60000".into()));
        assert!(args.contains(&"--input-seat=seat0".into()));
        for (key, flag) in [
            ("factotum", "factotum-agent"),
            ("pam-helper", "factotum-pam-helper"),
        ] {
            assert!(args.contains(&format!(
                "--{flag}={}",
                f.request.artifacts[key].path.display()
            )));
        }
    }
}

#[test]
fn changed_files_and_workload_cannot_pass_a_prepared_identity() {
    let mut f = Fixture::new("changed", "files");
    fs::write(&f.request.artifacts["peer"].path, b"changed").unwrap();
    assert!(
        validate(&f.request)
            .unwrap_err()
            .contains("artifact changed")
    );
    f.put("peer", b"must not execute", true);
    f.request.frames = 4;
    assert!(validate(&f.request).is_err());
    f.request.frames = 3;
    f.request.wire = "ipc".into();
    assert!(validate(&f.request).is_err());
    f.request.wire = "files".into();
    f.request.runtime_ms = 70_000;
    assert!(validate(&f.request).is_err());
    f.request.runtime_ms = 60_000;
    f.request.input_seat = "seat0 --extra".into();
    assert!(validate(&f.request).is_err());
    f.request.input_seat = "seat0".into();
    let helper = f.request.artifacts.remove("pam-helper").unwrap();
    assert!(validate(&f.request).is_err());
    f.request.artifacts.insert("pam-helper".into(), helper);
    fs::set_permissions(
        &f.request.artifacts["factotum"].path,
        fs::Permissions::from_mode(0o600),
    )
    .unwrap();
    assert!(validate(&f.request).is_err());
}

#[test]
fn helper_in_private_user_directory_is_refused_even_with_matching_hash() {
    let mut f = Fixture::new("helper-custody", "files");
    f.put("pam-helper", b"must not execute", true);
    assert!(
        xtask::shell_timing_native::validate_pam_helper(&f.request.artifacts["pam-helper"].path)
            .unwrap_err()
            .contains("root-owned, protected")
    );
    let link = f.root.join("helper-link");
    std::os::unix::fs::symlink(&f.request.artifacts["pam-helper"].path, &link).unwrap();
    f.request.artifacts.get_mut("pam-helper").unwrap().path = link;
    assert!(
        xtask::shell_timing_native::validate_pam_helper(&f.request.artifacts["pam-helper"].path)
            .unwrap_err()
            .contains("root-owned, protected")
    );
    let input = f.root.join("request.json");
    fs::write(&input, serde_json::to_vec(&f.request).unwrap()).unwrap();
    let output = f.root.join("plan.json");
    let result = xtask::shell_timing_native::run(&[
        "prepare-native".into(),
        input.display().to_string(),
        output.display().to_string(),
    ]);
    assert!(result.unwrap_err().contains("root-owned, protected"));
    assert!(!output.exists());
}

#[test]
fn peer_height_fixture_bound_is_512() {
    // Fixture bound only: 512 is the large presented panel; 513 must
    // not imply a larger (fullscreen-class) surface is supported.
    for wire in ["files", "ipc"] {
        let mut f = Fixture::new(&format!("height-{wire}"), wire);
        for (height, accepted) in [(24, true), (512, true), (513, false), (0, false)] {
            let config = serde_json::json!({"wire":wire,"output":1,"frames":3,"height":height,"hold_msec":60000});
            f.put("peer-config", config.to_string().as_bytes(), false);
            assert_eq!(
                validate(&f.request).is_ok(),
                accepted,
                "{wire} height {height}"
            );
        }
    }
}

#[test]
fn probe_configuration_is_bounded_and_bound_to_the_plan() {
    for wire in ["files", "ipc"] {
        let mut f = Fixture::new(&format!("probe-{wire}"), wire);
        for bytes in [0, 4194304, 1, 4194305] {
            let config = serde_json::json!({"wire":wire,"output":1,"frames":3,"height":24,"hold_msec":60000,"probe_bytes":bytes});
            f.put("peer-config", config.to_string().as_bytes(), false);
            assert_eq!(validate(&f.request).is_ok(), matches!(bytes, 0 | 4194304));
        }
    }
}

#[test]
fn profile_indirection_extra_clients_and_startup_are_refused() {
    let mut f = Fixture::new("profiles", "files");
    let profile = fs::read_to_string(&f.request.artifacts["profile"].path).unwrap();
    for bad in [
        profile.clone() + "include \"/tmp/elsewhere\"\n",
        profile.replace("startup", "startup \"/bin/true\""),
        profile.replace("startup", "startup {};"),
        profile.replace("startup", "shell-component \"other\" \"bar\" {}; startup"),
        profile.replace("gpu \"denied\"", "gpu \"direct\""),
        profile.replace("transport \"9p2000.L\"", "transport \"comparison-ipc\""),
        profile.replace("startup", "include \"/tmp/elsewhere\"; startup"),
    ] {
        f.put("profile", bad.as_bytes(), false);
        assert!(validate(&f.request).is_err(), "accepted {bad}");
    }
}

#[test]
fn plan_cli_rejects_tampering_before_any_run_directory_exists() {
    let f = Fixture::new("cli", "files");
    let path = f.root.join("plan.json");
    fs::write(&path, b"{}").unwrap();
    let out = f.root.join("not-created");
    let result = std::process::Command::new(env!("CARGO_BIN_EXE_xtask"))
        .args(["shell-timing", "run-native"])
        .arg(&path)
        .arg("0".repeat(64))
        .arg(&out)
        .env_remove("SOPHIA_SHELL_TIMING_ARM")
        .output()
        .unwrap();
    assert!(!result.status.success());
    assert!(String::from_utf8_lossy(&result.stderr).contains("plan digest differs"));
    assert!(!out.exists());
}

#[test]
fn physical_launch_requires_arm_and_actual_console_before_source_or_process_work() {
    let f = Fixture::new("unarmed", "files");
    let argv = validate(&f.request).unwrap();
    let bytes =
        serde_json::to_vec(&serde_json::json!({"schema":1,"request":f.request,"argv":argv}))
            .unwrap();
    let path = f.root.join("plan.json");
    fs::write(&path, &bytes).unwrap();
    let out = f.root.join("not-created");
    for armed in [false, true] {
        let mut command = std::process::Command::new(env!("CARGO_BIN_EXE_xtask"));
        command
            .args(["shell-timing", "run-native"])
            .arg(&path)
            .arg(format!("{:x}", Sha256::digest(&bytes)))
            .arg(&out)
            .stdin(std::process::Stdio::null())
            .env_remove("SOPHIA_SHELL_TIMING_ARM");
        if armed {
            command.env("SOPHIA_SHELL_TIMING_ARM", "1");
        }
        let result = command.output().unwrap();
        assert!(!result.status.success());
        let error = String::from_utf8_lossy(&result.stderr);
        assert!(
            error.contains(if armed {
                "run from the prepared console"
            } else {
                "SOPHIA_SHELL_TIMING_ARM=1"
            }),
            "{error}"
        );
        assert!(!out.exists());
    }
}

#[test]
fn observation_cannot_start_before_launch_prerequisites_or_without_its_frozen_flag() {
    use xtask::shell_timing_native::{CampaignObserver, run, run_observed};
    struct MustNotStart;
    impl CampaignObserver for MustNotStart {
        fn prepare(
            &mut self,
            _: &Request,
            _: &[String],
            _: &std::path::Path,
        ) -> Result<PathBuf, String> {
            panic!("observer must not start before attended/source checks")
        }
        fn observe(&mut self, _: u32, _: &std::path::Path) -> Result<(), String> {
            panic!("no child may have launched")
        }
        fn finish(&mut self, _: &std::path::Path) -> Result<(), String> {
            panic!("observer must not be entered before preparation")
        }
    }
    let mut f = Fixture::new("observed-unarmed", "files");
    let path = f.root.join("plan.json");
    let out = f.root.join("not-created");
    for enabled in [false, true] {
        f.request.environment_readback = enabled;
        let bytes = serde_json::to_vec(&serde_json::json!({
            "schema":1,"request":f.request,"argv":validate(&f.request).unwrap()
        }))
        .unwrap();
        fs::write(&path, &bytes).unwrap();
        let args = vec![
            "run-native".into(),
            path.display().to_string(),
            format!("{:x}", Sha256::digest(&bytes)),
            out.display().to_string(),
        ];
        if enabled {
            assert_eq!(
                run(&args).unwrap_err(),
                "environment readback requires the campaign observer and its frozen flag"
            );
        }
        let error = run_observed(&args, &mut MustNotStart).unwrap_err();
        if !enabled {
            assert_eq!(
                error,
                "environment readback requires the campaign observer and its frozen flag"
            );
        }
        assert!(!out.exists());
    }
}

#[test]
fn campaign_plan_verification_rechecks_argv_and_artifacts_without_execution() {
    let mut fixture = Fixture::new("campaign-plan", "files");
    let argv = validate(&fixture.request).unwrap();
    let mut plan = serde_json::json!({"schema":1,"request":fixture.request,"argv":argv});
    let bytes = serde_json::to_vec(&plan).unwrap();
    let (request, probe) = xtask::shell_timing_native::verify_prepared(&bytes).unwrap();
    assert_eq!(request.wire, "files");
    assert_eq!(probe, 0);
    plan["argv"][0] = serde_json::json!("/different-owner");
    assert!(
        xtask::shell_timing_native::verify_prepared(&serde_json::to_vec(&plan).unwrap()).is_err()
    );
    fixture.put("peer-config", b"changed", false);
    assert!(xtask::shell_timing_native::verify_prepared(&bytes).is_err());
}

#[test]
fn campaign_profiles_allow_wire_paths_but_not_policy_or_panel_size_drift() {
    use xtask::shell_timing_native::campaign_profile;
    let mut files = Fixture::new("campaign-profile-files", "files");
    let ipc = Fixture::new("campaign-profile-ipc", "ipc");
    validate(&files.request).unwrap();
    validate(&ipc.request).unwrap();
    assert_eq!(
        campaign_profile(&files.request).unwrap(),
        campaign_profile(&ipc.request).unwrap()
    );
    let profile = fs::read_to_string(&files.request.artifacts["profile"].path).unwrap();
    files.put(
        "profile",
        profile
            .replace("startup", "different-policy 1; startup")
            .as_bytes(),
        false,
    );
    validate(&files.request).unwrap();
    assert_ne!(
        campaign_profile(&files.request).unwrap(),
        campaign_profile(&ipc.request).unwrap()
    );
    let peer = fs::read_to_string(&files.request.artifacts["peer-config"].path).unwrap();
    files.put(
        "peer-config",
        peer.replace("\"height\":24", "\"height\":25").as_bytes(),
        false,
    );
    assert!(campaign_profile(&files.request).is_err());
}

#[test]
fn campaign_profile_properties_are_not_erased_with_arm_values() {
    use xtask::shell_timing_native::campaign_profile;
    let mut fixture = Fixture::new("campaign-profile-properties", "files");
    let profile = fs::read_to_string(&fixture.request.artifacts["profile"].path).unwrap();
    fixture.put(
        "profile",
        profile
            .replace("transport ", "transport extra=1 ")
            .as_bytes(),
        false,
    );
    validate(&fixture.request).unwrap();
    let first = campaign_profile(&fixture.request).unwrap();
    fixture.put(
        "profile",
        profile
            .replace("transport ", "transport extra=2 ")
            .as_bytes(),
        false,
    );
    validate(&fixture.request).unwrap();
    assert_ne!(first, campaign_profile(&fixture.request).unwrap());
}

#[test]
fn sealed_campaign_policy_signature_tracks_every_adapter_bound() {
    use xtask::shell_timing_native::campaign_image_bounds;
    let mut fixture = Fixture::new("campaign-image-bounds", "files");
    assert!(campaign_image_bounds(&fixture.request).unwrap().is_none());
    let mut peer: serde_json::Value =
        serde_json::from_slice(&fs::read(&fixture.request.artifacts["peer-config"].path).unwrap())
            .unwrap();
    peer["source"] = serde_json::json!("sealed");
    peer["image"] = serde_json::json!({"max_resource_bytes":4194304,"max_width":8192,"max_height":4096,"max_admitted_outputs":16,"transfer_slots":4,"transfer_timeout_ms":2000});
    fixture.request.source = xtask::shell_timing::ImageSource::Isb;
    fixture.put("peer-config", &serde_json::to_vec(&peer).unwrap(), false);
    validate(&fixture.request).unwrap();
    let expected = campaign_image_bounds(&fixture.request).unwrap();
    for field in [
        "max_resource_bytes",
        "max_width",
        "max_height",
        "max_admitted_outputs",
        "transfer_slots",
        "transfer_timeout_ms",
    ] {
        let mut changed = peer.clone();
        changed["image"][field] = serde_json::json!(changed["image"][field].as_u64().unwrap() + 1);
        fixture.put("peer-config", &serde_json::to_vec(&changed).unwrap(), false);
        assert_ne!(
            campaign_image_bounds(&fixture.request).unwrap(),
            expected,
            "{field}"
        );
    }
}

#[test]
fn reference_config_validates_against_declared_workload() {
    use xtask::shell_timing::{DrawWorkload, ImageSource};
    let mut f = Fixture::new("reference", "files");
    f.request.source = ImageSource::Mixed;
    f.request.reference_workload = Some(DrawWorkload::Bursty);
    f.put(
        "peer-config",
        br#"{"wire":"files","output":1,"frames":3,"source":"mixed","workload":"bursty"}"#,
        false,
    );
    assert!(validate(&f.request).is_ok());
    // Workload mismatch against the declared plan workload refuses.
    f.put(
        "peer-config",
        br#"{"wire":"files","output":1,"frames":3,"source":"mixed","workload":"idle"}"#,
        false,
    );
    assert!(validate(&f.request).is_err());
    // Journal spelling ring resolves to plan spelling owned_ring.
    f.request.source = ImageSource::OwnedRing;
    f.request.reference_workload = Some(DrawWorkload::Retained);
    f.put(
        "peer-config",
        br#"{"wire":"files","output":1,"frames":3,"source":"ring","workload":"retained"}"#,
        false,
    );
    assert!(validate(&f.request).is_ok());
    // Unknown keys refuse (the reference client refuses them too).
    f.put(
        "peer-config",
        br#"{"wire":"files","output":1,"frames":3,"source":"ring","workload":"retained","height":24}"#,
        false,
    );
    assert!(validate(&f.request).is_err());
}

#[test]
fn reference_capture_uses_its_config_and_checks_source_cadence_and_hold() {
    use xtask::shell_timing::{
        DrawEvidence, DrawSource, DrawWorkload, ImageSource, Journal, Offer, WorkloadMode,
    };
    use xtask::shell_timing_native::validate_captured_config;
    let mut f = Fixture::new("reference-capture", "files");
    f.request.source = ImageSource::Mixed;
    f.request.reference_workload = Some(DrawWorkload::Retained);
    let config = br#"{"wire":"files","output":1,"frames":3,"source":"mixed","workload":"retained","hold_ms":1000}"#;
    let mut metrics = Journal {
        schema: 6,
        wire: "files".into(),
        source: ImageSource::Mixed,
        probe_bytes: 0,
        workload: WorkloadMode::Fresh,
        retained_resources: None,
        interval_msec: None,
        ring: None,
        frame: None,
        draw: Some(DrawEvidence {
            source: DrawSource::Mixed,
            workload: DrawWorkload::Retained,
            draw_ready_usec: Some(1),
            ring_ready: None,
            batches: vec![],
            value_dues: vec![],
            hold_usec: 1_000_000,
        }),
        offers: (1..=3)
            .map(|generation| Offer {
                connection_epoch: 1,
                content_grant_epoch: 1,
                output: 1,
                candidate_generation: generation,
                submitted_monotonic_usec: generation,
                outcome: "presented".into(),
            })
            .collect(),
        uploads: vec![],
        permits: vec![],
        terminal_usec: vec![],
        placements: vec![],
        live_resources: vec![],
        retire_counters: None,
    };
    validate_captured_config(&metrics, &f.request, config).unwrap();
    metrics.draw.as_mut().unwrap().hold_usec -= 1;
    assert!(validate_captured_config(&metrics, &f.request, config).is_err());
    metrics.draw.as_mut().unwrap().hold_usec += 1;
    metrics.draw.as_mut().unwrap().workload = DrawWorkload::Continuous;
    assert!(validate_captured_config(&metrics, &f.request, config).is_err());
    metrics.draw.as_mut().unwrap().workload = DrawWorkload::Retained;
    metrics.source = ImageSource::Draw;
    assert!(validate_captured_config(&metrics, &f.request, config).is_err());
    metrics.source = ImageSource::Mixed;
    metrics.offers[0].output = 2;
    assert!(validate_captured_config(&metrics, &f.request, config).is_err());
    metrics.offers[0].output = 1;
    f.request.reference_workload = None;
    assert!(validate_captured_config(&metrics, &f.request, config).is_err());
}

#[test]
fn prepared_reference_arms_use_reference_decoder_through_reverification() {
    use xtask::shell_timing::{DrawWorkload, ImageSource};
    use xtask::shell_timing_native::{verify_panel_prepared, verify_prepared};
    let mut fixture = Fixture::new("reference-reverify", "files");
    for (source, expected) in [
        ("ring", ImageSource::OwnedRing),
        ("draw", ImageSource::Draw),
        ("mixed", ImageSource::Mixed),
    ] {
        fixture.request.source = expected;
        fixture.request.reference_workload = Some(DrawWorkload::Retained);
        let config = serde_json::json!({"wire":"files","output":1,"frames":3,"source":source,"workload":"retained","hold_ms":5000});
        fixture.put("peer-config", &serde_json::to_vec(&config).unwrap(), false);
        let argv = validate(&fixture.request).unwrap();
        let plan = serde_json::json!({"schema":1,"request":fixture.request,"argv":argv});
        let bytes = serde_json::to_vec(&plan).unwrap();
        assert_eq!(
            verify_prepared(&bytes).unwrap_err(),
            "reference plans require the panel diagnostic"
        );
        let (request, probe) = verify_panel_prepared(&bytes).unwrap();
        assert_eq!(request.source, expected);
        assert_eq!(probe, 0);
        assert_eq!(request.reference_workload, Some(DrawWorkload::Retained));
        // A config mutation after preparation still fails artifact binding.
        fs::write(&fixture.request.artifacts["peer-config"].path, b"changed").unwrap();
        assert!(
            verify_panel_prepared(&bytes)
                .unwrap_err()
                .contains("artifact changed")
        );
    }
}

#[test]
fn configuration_artifacts_must_not_be_group_or_other_writable() {
    let f = Fixture::new("config-mode", "files");
    for key in ["core", "profile", "peer-config"] {
        let path = &f.request.artifacts[key].path;
        for (mode, accepted) in [(0o664, false), (0o646, false), (0o644, true), (0o600, true)] {
            fs::set_permissions(path, fs::Permissions::from_mode(mode)).unwrap();
            assert_eq!(validate(&f.request).is_ok(), accepted, "{key} {mode:o}");
        }
    }
}

#[test]
fn retire_on_present_is_a_paired_owned_ring_gpu_setting() {
    use xtask::shell_timing::{ImageSource, Journal, RetireCounters, WorkloadMode};
    use xtask::shell_timing_native::{ProducerKind, validate_retire_counters};
    const FLAG: &str = "--experimental-shell-retire-on-present";
    let mut f = Fixture::new("retire-on-present", "files");
    f.request.source = ImageSource::OwnedRing;
    f.request.producer = ProducerKind::Gpu;
    f.request.frames = 2120;
    let profile = fs::read_to_string(&f.request.artifacts["profile"].path).unwrap();
    f.put(
        "profile",
        profile
            .replace("gpu \"denied\"", "gpu \"direct\"")
            .as_bytes(),
        false,
    );
    let mut config = serde_json::json!({"wire":"files","source":"owned_ring","output":1,
        "frames":2120,"height":24,"hold_msec":60000,"ring_slots":2});
    f.put("peer-config", config.to_string().as_bytes(), false);
    let plain = validate(&f.request).unwrap();
    assert!(!plain.iter().any(|arg| arg == FLAG));
    assert!(
        serde_json::to_value(&f.request)
            .unwrap()
            .get("retire_on_present")
            .is_none()
    );
    // The pair is the setting: either half alone is refused.
    f.request.retire_on_present = true;
    assert!(validate(&f.request).is_err(), "flag without key");
    config["retire_on_present"] = true.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    let both = validate(&f.request).unwrap();
    assert_eq!(&both[..plain.len()], plain);
    assert_eq!(both.last().unwrap(), FLAG);
    assert_eq!(
        serde_json::to_value(&f.request).unwrap()["retire_on_present"],
        true
    );
    f.request.retire_on_present = false;
    assert!(validate(&f.request).is_err(), "key without flag");
    config["retire_on_present"] = false.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(
        validate(&f.request).is_ok(),
        "explicit false key is the W2 control"
    );
    for value in [serde_json::Value::Null, 1.into(), "true".into()] {
        let mut bad = config.clone();
        bad["retire_on_present"] = value;
        f.put("peer-config", bad.to_string().as_bytes(), false);
        assert!(validate(&f.request).is_err(), "non-boolean key");
    }
    // Only the files owned-ring GPU peer carries it.
    config["retire_on_present"] = true.into();
    f.request.retire_on_present = true;
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_ok());
    f.request.producer = ProducerKind::Cpu;
    assert!(validate(&f.request).is_err(), "cpu producer");
    f.request.producer = ProducerKind::Gpu;
    config["source"] = "dma_buf".into();
    config.as_object_mut().unwrap().remove("ring_slots");
    f.request.source = ImageSource::DmaBuf;
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err(), "dma_buf source");

    // Postflight: counters are exact for the declared mode; an uncounted
    // journal keeps its acceptance only when no key was declared.
    let counters = |sent: u64| RetireCounters {
        retire_counter_schema: 1,
        explicit_retires_sent: sent,
        predecessor_releases_received: 2119,
    };
    let mut metrics = Journal {
        ring: None,
        draw: None,
        frame: None,
        schema: 7,
        wire: "files".into(),
        source: ImageSource::OwnedRing,
        probe_bytes: 0,
        workload: WorkloadMode::Fresh,
        retained_resources: None,
        interval_msec: None,
        offers: vec![],
        uploads: vec![],
        permits: vec![],
        terminal_usec: vec![],
        placements: vec![],
        live_resources: vec![],
        retire_counters: None,
    };
    assert!(validate_retire_counters(&metrics, None, 2120).is_ok());
    assert!(validate_retire_counters(&metrics, Some(false), 2120).is_err());
    assert!(validate_retire_counters(&metrics, Some(true), 2120).is_err());
    metrics.retire_counters = Some(counters(2119));
    assert!(validate_retire_counters(&metrics, None, 2120).is_ok());
    assert!(validate_retire_counters(&metrics, Some(false), 2120).is_ok());
    assert!(validate_retire_counters(&metrics, Some(true), 2120).is_err());
    assert!(validate_retire_counters(&metrics, Some(false), 2121).is_err());
    metrics.retire_counters = Some(counters(0));
    assert!(validate_retire_counters(&metrics, None, 2120).is_err());
    assert!(validate_retire_counters(&metrics, Some(false), 2120).is_err());
    assert!(validate_retire_counters(&metrics, Some(true), 2120).is_ok());
    metrics.retire_counters = Some(RetireCounters {
        retire_counter_schema: 2,
        ..counters(0)
    });
    assert!(validate_retire_counters(&metrics, Some(true), 2120).is_err());
}

#[test]
fn declared_peer_producer_matches_the_request_and_cpu_is_plain_owned_ring() {
    use xtask::shell_timing::ImageSource;
    use xtask::shell_timing_native::ProducerKind;
    let ring = |extra: &str| {
        format!(
            r#"{{"wire":"files","source":"owned_ring","output":1,"frames":3,"height":24,"hold_msec":60000,"ring_slots":2{extra}}}"#
        )
    };
    // CPU producer: request cpu (profile gpu denied) and peer "cpu".
    let mut f = Fixture::new("producer-cpu", "files");
    f.request.source = ImageSource::OwnedRing;
    f.put("peer-config", ring("").as_bytes(), false);
    assert!(validate(&f.request).is_ok(), "historical: no peer key");
    for (extra, accepted) in [
        (r#","producer":"cpu""#, true),
        (r#","producer":"gpu""#, false),
        (r#","producer":null"#, false),
        (r#","producer":"CPU""#, false),
        (r#","producer":"cpu_shm""#, false),
        (r#","producer":1"#, false),
        (r#","producer":true"#, false),
        (r#","producer":"cpu","producer":"cpu""#, false),
        (r#","producer":"cpu","dma_reuse":false"#, false),
        (r#","producer":"cpu","capture_profile":true"#, false),
    ] {
        f.put("peer-config", ring(extra).as_bytes(), false);
        assert_eq!(validate(&f.request).is_ok(), accepted, "{extra}");
    }
    // A CPU producer exists only as a plain owned-ring arm.
    let mut f = Fixture::new("producer-cpu-bytes", "ipc");
    f.put(
        "peer-config",
        br#"{"wire":"ipc","output":1,"frames":3,"height":24,"hold_msec":60000,"producer":"cpu"}"#,
        false,
    );
    assert!(validate(&f.request).is_err());
    // GPU producer: request gpu with the direct grant and peer "gpu".
    let mut f = Fixture::new("producer-gpu", "files");
    f.request.source = ImageSource::OwnedRing;
    f.request.producer = ProducerKind::Gpu;
    let profile = fs::read_to_string(f.request.artifacts["profile"].path.clone()).unwrap();
    f.put(
        "profile",
        profile
            .replace("gpu \"denied\"", "gpu \"direct\"")
            .as_bytes(),
        false,
    );
    for (extra, accepted) in [
        ("", true),
        (r#","producer":"gpu""#, true),
        (r#","producer":"cpu""#, false),
    ] {
        f.put("peer-config", ring(extra).as_bytes(), false);
        assert_eq!(validate(&f.request).is_ok(), accepted, "{extra}");
    }
}

#[test]
fn producer_receipt_is_exact_once_and_never_crosses_modes() {
    use xtask::shell_timing::ImageSource;
    use xtask::shell_timing_native::{CPU_PRODUCER_RECEIPT, validate_producer_receipt};
    let mut f = Fixture::new("receipt", "files");
    f.request.source = ImageSource::OwnedRing;
    let config = |key: &str| {
        format!(
            r#"{{"wire":"files","source":"owned_ring","output":1,"frames":3,"height":24,"hold_msec":60000,"ring_slots":2{key}}}"#
        )
    };
    let cpu = config(r#","producer":"cpu""#);
    let gpu = config(r#","producer":"gpu""#);
    let absent = config("");
    let host = "sophia_shell_native_completion schema=1\n";
    let prepare = "gpu_bar_prepare schema=1 arm=owned_ring generation=1 resource_id=1 start_usec=1 end_usec=2\n";
    let exact = format!("{host}{CPU_PRODUCER_RECEIPT}\n{prepare}");
    let check = |config: &str, capture: &str| -> Result<Option<serde_json::Value>, String> {
        validate_producer_receipt(&f.request, config.as_bytes(), capture)
    };
    // CPU: exactly one exact receipt, retained in native samples.
    assert_eq!(
        check(&cpu, &exact).unwrap(),
        Some(serde_json::json!({"kind": "cpu", "receipt": CPU_PRODUCER_RECEIPT}))
    );
    assert!(check(&cpu, &format!("  {CPU_PRODUCER_RECEIPT}\n")).is_ok());
    for capture in [
        host.to_owned(),
        format!("{CPU_PRODUCER_RECEIPT}\n{CPU_PRODUCER_RECEIPT}\n"),
        format!("{CPU_PRODUCER_RECEIPT} \n"),
        format!("{CPU_PRODUCER_RECEIPT} extra=1\n"),
        format!("x {CPU_PRODUCER_RECEIPT}\n"),
        "cpu_bar schema=1 producer=cpu_shm source=owned_ring fill=shade_mod128_a255\n".into(),
        "cpu_bar schema=2 source=owned_ring producer=cpu_shm fill=shade_mod128_a255\n".into(),
        format!(
            "{exact}gpu_bar schema=1 arm=owned_ring producer=vello_wgpu gpu_time=unavailable\n"
        ),
        format!("{exact}gpu_bar_gpu_admission schema=2 status=ready\n"),
        format!("{exact}x gpu_bar_gpu_admission schema=2 status=ready\n"),
        format!("{exact}gpu_bar_profile schema=1\n"),
    ] {
        assert!(check(&cpu, &capture).is_err(), "{capture}");
    }
    // GPU or historical absent key: no CPU receipt, and no new evidence.
    let gpu_capture = format!(
        "{host}gpu_bar schema=1 arm=owned_ring producer=vello_wgpu gpu_time=unavailable gpu_bar_gpu_admission schema=2 status=ready\n{prepare}"
    );
    for config in [&gpu, &absent] {
        assert_eq!(check(config, &gpu_capture).unwrap(), None);
        assert_eq!(check(config, host).unwrap(), None);
        assert!(check(config, &exact).is_err());
        assert!(check(config, &format!("{gpu_capture}x {CPU_PRODUCER_RECEIPT}\n")).is_err());
    }
    // Malformed configs refuse before any receipt is read.
    assert!(check(&config(r#","producer":null"#), &exact).is_err());
}

#[test]
fn cpu_w2_requires_the_exact_cpu_peer_and_preserves_gpu_denial() {
    use xtask::shell_timing::ImageSource;
    use xtask::shell_timing_native::ProducerKind;
    const FLAG: &str = "--experimental-shell-retire-on-present";
    let mut f = Fixture::new("cpu-w2", "files");
    f.request.source = ImageSource::OwnedRing;
    f.request.producer = ProducerKind::Cpu;
    let mut config = serde_json::json!({"wire":"files","source":"owned_ring","output":1,
        "frames":3,"height":24,"hold_msec":60000,"ring_slots":2,"producer":"cpu"});
    f.put("peer-config", config.to_string().as_bytes(), false);
    let plain = validate(&f.request).unwrap();
    assert!(!plain.iter().any(|arg| arg == FLAG));
    f.request.retire_on_present = true;
    assert!(validate(&f.request).is_err(), "missing peer intent setting");
    config["retire_on_present"] = true.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    let candidate = validate(&f.request).unwrap();
    assert_eq!(&candidate[..plain.len()], plain);
    assert_eq!(candidate.last().unwrap(), FLAG);
    for value in [None, Some("gpu")] {
        let mut changed = config.clone();
        if let Some(value) = value {
            changed["producer"] = value.into();
        } else {
            changed.as_object_mut().unwrap().remove("producer");
        }
        f.put("peer-config", changed.to_string().as_bytes(), false);
        assert!(
            validate(&f.request).is_err(),
            "W2 must not infer a CPU peer"
        );
    }
    f.put("peer-config", config.to_string().as_bytes(), false);
    let profile = fs::read_to_string(&f.request.artifacts["profile"].path).unwrap();
    assert!(profile.contains("gpu \"denied\""));
    f.put(
        "profile",
        profile
            .replace("gpu \"denied\"", "gpu \"direct\"")
            .as_bytes(),
        false,
    );
    assert!(
        validate(&f.request).is_err(),
        "CPU W2 must not grant GPU access"
    );
}

#[test]
fn frame_transactions_require_both_permissions_and_preserve_ordinary_argv() {
    const FLAG: &str = "--experimental-native-frame-transaction";
    let mut f = Fixture::new("frame-transactions", "files");
    f.request.source = xtask::shell_timing::ImageSource::OwnedRing;
    let mut config = serde_json::json!({"wire":"files","source":"owned_ring","producer":"cpu","output":1,
        "frames":3,"height":24,"hold_msec":60000,"ring_slots":2});
    f.put("peer-config", config.to_string().as_bytes(), false);
    let ordinary = validate(&f.request).unwrap();
    assert!(
        serde_json::to_value(&f.request)
            .unwrap()
            .get("frame_transactions")
            .is_none()
    );
    assert!(!ordinary.iter().any(|a| a == FLAG));
    f.request.frame_transactions = true;
    assert!(validate(&f.request).is_err());
    config["frame_transactions"] = true.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    let enabled = validate(&f.request).unwrap();
    assert_eq!(enabled.iter().filter(|a| a.as_str() == FLAG).count(), 1);
    assert_eq!(&enabled[..ordinary.len()], ordinary);
    f.request.frame_transactions = false;
    assert!(validate(&f.request).is_err());
    f.request.frame_transactions = true;
    for (field, value) in [
        ("frame_transactions", serde_json::json!(null)),
        ("frame_transactions", serde_json::json!("true")),
        ("ring_slots", serde_json::json!(3)),
        ("producer", serde_json::json!("gpu")),
        ("retire_on_present", serde_json::json!(false)),
        ("dma_reuse", serde_json::json!(false)),
    ] {
        let mut changed = config.clone();
        changed[field] = value;
        f.put("peer-config", changed.to_string().as_bytes(), false);
        assert!(validate(&f.request).is_err(), "{field}");
    }
    f.put("peer-config", config.to_string().as_bytes(), false);
    f.request.retire_on_present = true;
    assert!(validate(&f.request).is_err());
    f.request.retire_on_present = false;
    f.request.managed_destination_reuse = true;
    assert!(validate(&f.request).is_err());
}

#[test]
fn terminal_only_requires_paired_sft_permission_and_preserves_ordinary_requests() {
    const FLAG: &str = "--experimental-native-frame-terminal-only";
    let mut f = Fixture::new("terminal-only", "files");
    f.request.source = xtask::shell_timing::ImageSource::OwnedRing;
    f.request.frame_transactions = true;
    f.request.frames = 4;
    let mut config = serde_json::json!({"wire":"files","source":"owned_ring","producer":"cpu","output":1,
        "frames":4,"height":24,"hold_msec":60000,"ring_slots":2,"frame_transactions":true});
    f.put("peer-config", config.to_string().as_bytes(), false);
    let ordinary = validate(&f.request).unwrap();
    assert!(!ordinary.iter().any(|a| a == FLAG));
    assert!(
        serde_json::to_value(&f.request)
            .unwrap()
            .get("frame_terminal_only")
            .is_none()
    );
    config["terminal_only"] = true.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err());
    f.request.frame_terminal_only = true;
    let terminal = validate(&f.request).unwrap();
    assert_eq!(terminal.iter().filter(|a| a.as_str() == FLAG).count(), 1);
    assert_eq!(&terminal[..ordinary.len()], ordinary);
    let metrics = xtask::shell_timing::collect_terminal_frame_metrics(
        include_str!("fixtures/sft/schema8-terminal-h24.ndjson"),
        4,
    )
    .unwrap();
    xtask::shell_timing_native::validate_captured_config(
        &metrics,
        &f.request,
        config.to_string().as_bytes(),
    )
    .unwrap();
    let ordinary_metrics =
        xtask::shell_timing::collect_metrics(include_str!("fixtures/sft/schema8-h24.ndjson"), 4)
            .unwrap();
    assert!(
        xtask::shell_timing_native::validate_captured_config(
            &ordinary_metrics,
            &f.request,
            config.to_string().as_bytes()
        )
        .is_err()
    );
    f.request.frame_terminal_only = false;
    assert!(
        xtask::shell_timing_native::validate_captured_config(
            &metrics,
            &f.request,
            config.to_string().as_bytes()
        )
        .is_err()
    );
    f.request.frame_terminal_only = true;

    f.request.frame_transactions = false;
    assert!(validate(&f.request).is_err());
    f.request.frame_transactions = true;
    for value in [
        serde_json::json!(false),
        serde_json::json!(null),
        serde_json::json!("true"),
    ] {
        config["terminal_only"] = value;
        f.put("peer-config", config.to_string().as_bytes(), false);
        assert!(validate(&f.request).is_err());
    }
}

#[test]
fn lean_requires_terminal_only_and_paired_peer_permission() {
    const FLAG: &str = "--experimental-native-frame-lean";
    let mut f = Fixture::new("lean", "files");
    f.request.source = xtask::shell_timing::ImageSource::OwnedRing;
    f.request.frame_transactions = true;
    f.request.frame_terminal_only = true;
    f.request.frames = 4;
    let mut config = serde_json::json!({"wire":"files","source":"owned_ring","producer":"cpu","output":1,
        "frames":4,"height":24,"hold_msec":60000,"ring_slots":2,"frame_transactions":true,
        "terminal_only":true});
    f.put("peer-config", config.to_string().as_bytes(), false);
    let terminal = validate(&f.request).unwrap();
    assert!(!terminal.iter().any(|a| a == FLAG));
    assert!(
        serde_json::to_value(&f.request)
            .unwrap()
            .get("frame_lean")
            .is_none()
    );
    config["lean"] = true.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert!(validate(&f.request).is_err());
    f.request.frame_lean = true;
    let lean = validate(&f.request).unwrap();
    assert_eq!(lean.iter().filter(|a| a.as_str() == FLAG).count(), 1);
    assert_eq!(&lean[..terminal.len()], terminal);
    // Lean removes no peer-logged event, so a terminal-only capture validates
    // under lean; only the paired permission must agree.
    let metrics = xtask::shell_timing::collect_terminal_frame_metrics(
        include_str!("fixtures/sft/schema8-terminal-h24.ndjson"),
        4,
    )
    .unwrap();
    xtask::shell_timing_native::validate_captured_config(
        &metrics,
        &f.request,
        config.to_string().as_bytes(),
    )
    .unwrap();
    config["matched_early"] = true.into();
    f.put("peer-config", config.to_string().as_bytes(), false);
    assert_eq!(validate(&f.request).unwrap(), lean);
    f.request.frame_lean = false;
    assert!(
        xtask::shell_timing_native::validate_captured_config(
            &metrics,
            &f.request,
            config.to_string().as_bytes()
        )
        .is_err()
    );
    f.request.frame_lean = true;
    f.request.frame_terminal_only = false;
    assert!(validate(&f.request).is_err());
}
