use super::*;
const CONFIG: &str = r#"{"wire":"files","source":"owned_ring","producer":"cpu","ring_slots":2,"output":1,"frames":2120,"height":24,"hold_msec":60000}"#;
#[test]
fn default_cpu_mode_and_explicit_legacy_are_both_bounded() {
    assert_eq!(
        Config::parse(CONFIG).unwrap().frame_transactions,
        cfg!(feature = "experimental-frame-transactions")
    );
    let mut value: serde_json::Value = serde_json::from_str(CONFIG).unwrap();
    value["frame_transactions"] = true.into();
    assert_eq!(
        Config::parse(&value.to_string()).is_ok(),
        cfg!(feature = "experimental-frame-transactions")
    );
    value["frame_transactions"] = false.into();
    assert!(
        !Config::parse(&value.to_string())
            .unwrap()
            .frame_transactions
    );
    for (key, bad) in [
        ("frame_transactions", serde_json::json!("true")),
        ("frame_transactions", serde_json::json!(null)),
        ("ring_slots", serde_json::json!(3)),
        ("producer", serde_json::json!("gpu")),
        ("source", serde_json::json!("dma_buf")),
        ("wire", serde_json::json!("ipc")),
        ("frames", serde_json::json!(0)),
        ("frames", serde_json::json!(10001)),
        ("height", serde_json::json!(513)),
        ("output", serde_json::json!(0)),
        ("hold_msec", serde_json::json!(600001)),
        ("retire_on_present", serde_json::json!(true)),
    ] {
        let mut bad_value = value.clone();
        bad_value[key] = bad;
        assert!(Config::parse(&bad_value.to_string()).is_err(), "{key}");
    }
}
#[test]
fn pixels_match_the_held_shade_workload_and_keep_alpha_opaque() {
    let mut guarded = [0xa5; 46];
    for generation in 0..256 {
        for length in [0, 4, 12, 16, 32, 44] {
            guarded.fill(0xa5);
            fill_cpu(&mut guarded[1..1 + length], generation);
            let shade = (generation % 128) as u8;
            assert!(
                guarded[1..1 + length]
                    .chunks_exact(4)
                    .all(|pixel| pixel == [shade, shade, shade, 255])
            );
            assert_eq!(guarded[0], 0xa5);
            assert!(guarded[1 + length..].iter().all(|&v| v == 0xa5));
        }
    }
}

#[test]
fn terminal_only_is_explicit_and_cannot_weaken_to_legacy() {
    let mut value: serde_json::Value = serde_json::from_str(CONFIG).unwrap();
    assert!(!Config::parse(CONFIG).unwrap().terminal_only);
    value["frame_transactions"] = false.into();
    value["terminal_only"] = true.into();
    assert!(Config::parse(&value.to_string()).is_err());
    value["frame_transactions"] = true.into();
    assert_eq!(
        Config::parse(&value.to_string()).is_ok(),
        cfg!(feature = "experimental-frame-transactions")
    );
    value["terminal_only"] = "true".into();
    assert!(Config::parse(&value.to_string()).is_err());
}
