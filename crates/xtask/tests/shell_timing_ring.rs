use serde_json::{Value, json};
use xtask::shell_timing::{ImageSource, collect_metrics};

fn rows() -> Vec<Value> {
    let mut rows = vec![
        json!({"event":"start","frames":3,"wire":"files","source":"owned_ring","probe_bytes":0,"workload":"fresh","ring_slots":2}),
        json!({"event":"ring_ready","connection_epoch":1,"content_grant_epoch":2,"channel":3,"ring":4,"ring_generation":1,"slots":2,"pixel_bytes":184320,"admitted_usec":1,"ready_usec":2}),
    ];
    for f in 1..=3 {
        let base = f * 100;
        let id = (f - 1) % 2 + 1;
        let generation = (f - 1) / 2 + 1;
        rows.extend([
            json!({"event":"ring_offer","offer":f,"slot":(f-1)%2,"slot_generation":2*f,"fill_start_usec":base,
                "upload":{"connection_epoch":1,"content_grant_epoch":2,"output":7,"candidate_generation":f,
                    "resource_id":id,"resource_generation":generation,"width":1920,"height":24,"total_bytes":184320,"begin_usec":base+1}}),
            json!({"event":"ring_accepted","offer":f,"resource_id":id,"resource_generation":generation,"accepted_usec":base+2}),
            json!({"event":"slot_released","offer":f,"slot":(f-1)%2,"slot_generation":2*f,
                "resource_id":id,"resource_generation":generation,"released_usec":base+3}),
            json!({"event":"permit","generation":f,"demand_usec":base+4,"received_usec":base+5}),
            json!({"event":"offer","connection_epoch":1,"content_grant_epoch":2,"output":7,"candidate_generation":f,"submitted_monotonic_usec":base+6}),
            json!({"event":"terminal","connection_epoch":1,"content_grant_epoch":2,"output":7,"candidate_generation":f,"outcome":"presented","kind":2,"reason":0,"observed_monotonic_usec":base+8}),
        ]);
    }
    rows.push(json!({"event":"end","offered":3,"completed":3}));
    for row in &mut rows {
        row["schema"] = 5.into();
    }
    rows
}

fn encode(rows: &[Value]) -> String {
    rows.iter().map(|row| format!("{row}\n")).collect()
}

fn sdk_rows() -> Vec<Value> {
    let mut rows = rows();
    for row in &mut rows {
        row["schema"] = 7.into();
        match row["event"].as_str().unwrap() {
            "ring_ready" => row["admitted_usec"] = Value::Null,
            "ring_offer" | "slot_released" => {
                row["slot"] = 0.into();
                row["slot_generation"] = Value::Null;
            }
            _ => {}
        }
    }
    rows
}

#[test]
fn sdk_ring_records_observed_custody_without_private_sdk_fields() {
    let mut rows = sdk_rows();
    // Acceptance and settlement may be observed in the same poll.
    rows[4]["released_usec"] = rows[3]["accepted_usec"].clone();
    let metrics = collect_metrics(&encode(&rows), 3).unwrap();
    assert_eq!(metrics.schema, 7);
    let ring = metrics.ring.unwrap();
    assert!(ring.registration.admitted_usec.is_none());
    assert!(
        ring.copies
            .iter()
            .all(|c| c.slot == 0 && c.slot_generation.is_none())
    );

    for (row, key, value) in [
        (1, "admitted_usec", json!(1)),
        (2, "slot_generation", json!(2)),
        (2, "slot", json!(2)),
        (4, "slot", json!(1)),
        (4, "slot_generation", json!(2)),
        (4, "released_usec", json!(101)),
        (3, "resource_generation", json!(2)),
        (0, "interval_msec", json!(100)),
        (0, "workload", json!("retained")),
        (3, "schema", json!(5)),
    ] {
        let mut bad = sdk_rows();
        bad[row][key] = value;
        assert!(collect_metrics(&encode(&bad), 3).is_err(), "{row}:{key}");
    }
    // SDK observations cannot be relabeled as raw-protocol evidence.
    for row in &mut rows {
        row["schema"] = 5.into();
    }
    assert!(collect_metrics(&encode(&rows), 3).is_err());
}

#[test]
fn ring_custody_is_distinct_and_slots_can_recycle_before_resource_release() {
    let metrics = collect_metrics(&encode(&rows()), 3).unwrap();
    assert_eq!(metrics.source, ImageSource::OwnedRing);
    assert_eq!(metrics.uploads.len(), 3);
    assert!(
        metrics
            .uploads
            .iter()
            .all(|copy| copy.released_usec.is_none())
    );
    let ring = metrics.ring.unwrap();
    assert_eq!(ring.registration.slots, 2);
    assert_eq!(ring.copies[2].slot, 0);
    assert_eq!(ring.copies[2].slot_generation, Some(6));
    assert_eq!(ring.copies[2].resource_generation, 2);
    assert_eq!(ring.copies[2].fill_start_usec, 300);
    assert_eq!(metrics.offers[2].candidate_generation, 3);
}

#[test]
fn ring_candidates_require_exact_kernel_completions_on_every_head() {
    let metrics = collect_metrics(&encode(&rows()), 3).unwrap();
    let mut host = String::new();
    for frame in 1..=3 {
        for head in [11, 12] {
            host.push_str(&format!("sophia_shell_native_binding schema=1 connection_epoch=1 content_grant_epoch=2 output=7 candidate_generation={frame} native_owner=5 native_frame={frame} head={head} target_generation=8 heads=2 mode_refresh_millihz=60000\n"));
        }
        host.push_str(&format!("sophia_shell_native_completion schema=1 output=7 native_owner=5 native_frame={frame} heads=2 monotonic_usec={} timestamp_source=kernel missing_kernel_timestamp=0\n",frame*100+7));
    }
    let joined = xtask::shell_timing::join(&host, &metrics.offers, 60000, 3).unwrap();
    assert_eq!(joined.len(), 3);
    assert!(
        joined
            .iter()
            .all(|sample| sample.heads == 2 && sample.latency_usec == 1)
    );
    assert!(
        xtask::shell_timing::join(
            &host.replace("timestamp_source=kernel", "timestamp_source=monotonic"),
            &metrics.offers,
            60000,
            3
        )
        .is_err()
    );
    let missing = host
        .lines()
        .filter(|line| !line.contains("head=12"))
        .collect::<Vec<_>>()
        .join("\n")
        + "\n";
    assert!(xtask::shell_timing::join(&missing, &metrics.offers, 60000, 3).is_err());
}

#[test]
fn ring_journal_rejects_identity_geometry_and_lifetime_substitution() {
    for (row, key, value) in [
        (0, "source", json!("sealed")),
        (0, "ring_slots", json!(1)),
        (0, "probe_bytes", json!(4194304)),
        (0, "workload", json!("retained")),
        (1, "slots", json!(3)),
        (1, "admitted_usec", json!(3)),
        (1, "admitted_usec", Value::Null),
        (1, "pixel_bytes", json!(184324)),
        (1, "connection_epoch", json!(0)),
        (2, "event", json!("upload_offer")),
        (2, "slot", json!(1)),
        (2, "slot_generation", json!(1)),
        (2, "slot_generation", Value::Null),
        (2, "fill_start_usec", json!(0)),
        (3, "offer", json!(2)),
        (3, "resource_generation", json!(2)),
        (4, "slot_generation", json!(4)),
        (4, "slot_generation", Value::Null),
        (4, "released_usec", json!(101)),
        (5, "demand_usec", json!(102)),
        (6, "output", json!(8)),
        (7, "kind", json!(3)),
        (7, "schema", json!(2)),
        (7, "observed_monotonic_usec", json!(105)),
        (20, "completed", json!(2)),
    ] {
        let mut bad = rows();
        bad[row][key] = value;
        assert!(
            collect_metrics(&encode(&bad), 3).is_err(),
            "accepted row {row} key {key}"
        );
    }
    for key in [
        "resource_id",
        "resource_generation",
        "candidate_generation",
        "total_bytes",
        "content_grant_epoch",
    ] {
        let mut bad = rows();
        bad[14]["upload"][key] = 99.into();
        assert!(collect_metrics(&encode(&bad), 3).is_err(), "accepted {key}");
    }
    let mut bad = rows();
    bad.swap(3, 4);
    assert!(collect_metrics(&encode(&bad), 3).is_err());
    let mut bad = rows();
    bad[3]["forged"] = true.into();
    assert!(collect_metrics(&encode(&bad), 3).is_err());
    let mut bad = rows();
    bad[1]["forged"] = true.into();
    assert!(collect_metrics(&encode(&bad), 3).is_err());
    let valid = encode(&rows());
    assert!(collect_metrics(valid.trim_end(), 3).is_err());
    assert!(collect_metrics(&valid, 2).is_err());
}

/// Frames 250 ms apart with absolute due times 50 us before each fill.
fn bursty_rows() -> Vec<Value> {
    let mut rows = rows();
    rows[0]["interval_msec"] = 250.into();
    for f in 0..3u64 {
        let shift = f * 250_000;
        for row in &mut rows[2 + 6 * f as usize..8 + 6 * f as usize] {
            for key in [
                "fill_start_usec",
                "accepted_usec",
                "released_usec",
                "demand_usec",
                "received_usec",
                "submitted_monotonic_usec",
                "observed_monotonic_usec",
            ] {
                if let Some(t) = row.get(key).and_then(Value::as_u64) {
                    row[key] = (t + shift).into();
                }
            }
            if let Some(t) = row["upload"]["begin_usec"].as_u64() {
                row["upload"]["begin_usec"] = (t + shift).into();
            }
        }
        rows[2 + 6 * f as usize]["due_usec"] = (50 + shift).into();
    }
    rows
}

#[test]
fn bursty_ring_journal_binds_every_offer_to_one_absolute_schedule() {
    let metrics = collect_metrics(&encode(&bursty_rows()), 3).unwrap();
    assert_eq!(metrics.interval_msec, Some(250));
    let ring = metrics.ring.as_ref().unwrap();
    assert_eq!(ring.copies[2].due_usec, Some(500_050));
    assert_eq!(ring.copies[2].fill_start_usec, 500_300);
    // A late fill keeps later deadlines on the original schedule.
    let mut late = bursty_rows();
    for (row, key) in [(2, "fill_start_usec"), (3, "accepted_usec")] {
        late[row][key] = 240_000.into();
    }
    late[2]["upload"]["begin_usec"] = 240_000.into();
    for (row, key) in [
        (4, "released_usec"),
        (5, "demand_usec"),
        (5, "received_usec"),
        (6, "submitted_monotonic_usec"),
        (7, "observed_monotonic_usec"),
    ] {
        late[row][key] = 240_001.into();
    }
    assert!(collect_metrics(&encode(&late), 3).is_ok());
    // Historical fresh evidence keeps its exact serialized shape.
    let fresh = collect_metrics(&encode(&rows()), 3).unwrap();
    assert_eq!(fresh.interval_msec, None);
    assert!(!serde_json::to_string(&fresh).unwrap().contains("due_usec"));
}

#[test]
fn bursty_ring_journal_refuses_missing_shifted_or_unpaced_due_times() {
    for (row, key, value) in [
        (0, "interval_msec", json!(0)),
        (0, "interval_msec", json!(10_001)),
        (0, "interval_msec", json!(251)),
        (2, "due_usec", json!(1)),   // before readiness
        (2, "due_usec", json!(101)), // after its fill started
        (8, "due_usec", json!(250_049)),
        (14, "due_usec", json!(500_051)),
    ] {
        let mut bad = bursty_rows();
        bad[row][key] = value;
        assert!(
            collect_metrics(&encode(&bad), 3).is_err(),
            "accepted row {row} {key}"
        );
    }
    for row in [2, 8, 14] {
        let mut bad = bursty_rows();
        bad[row].as_object_mut().unwrap().remove("due_usec");
        assert!(collect_metrics(&encode(&bad), 3).is_err(), "row {row}");
    }
    let mut bad = bursty_rows();
    bad[0].as_object_mut().unwrap().remove("interval_msec");
    assert!(collect_metrics(&encode(&bad), 3).is_err());
    let mut bad = rows();
    bad[2]["due_usec"] = 50.into();
    assert!(collect_metrics(&encode(&bad), 3).is_err());
}

/// Three 640x24 tiles copied once through two slots, then rotated per frame.
fn retained_rows() -> Vec<Value> {
    let mut rows = vec![
        json!({"event":"start","frames":3,"wire":"files","source":"owned_ring","probe_bytes":0,"workload":"retained","retained_resources":3,"ring_slots":2}),
        json!({"event":"ring_ready","connection_epoch":1,"content_grant_epoch":2,"channel":3,"ring":4,"ring_generation":1,"slots":2,"pixel_bytes":184320,"admitted_usec":1,"ready_usec":2}),
    ];
    for tile in 1..=3u64 {
        let base = tile * 10;
        rows.extend([
            json!({"event":"ring_offer","offer":tile,"slot":(tile-1)%2,"slot_generation":2*tile,"fill_start_usec":base,
                "upload":{"connection_epoch":1,"content_grant_epoch":2,"output":7,"candidate_generation":0,
                    "resource_id":tile,"resource_generation":1,"width":640,"height":24,"total_bytes":61440,"begin_usec":base+1}}),
            json!({"event":"ring_accepted","offer":tile,"resource_id":tile,"resource_generation":1,"accepted_usec":base+2}),
            json!({"event":"slot_released","offer":tile,"slot":(tile-1)%2,"slot_generation":2*tile,
                "resource_id":tile,"resource_generation":1,"released_usec":base+3}),
        ]);
    }
    for f in 1..=3u64 {
        let base = f * 100;
        let placements: Vec<Value> = (0..3u64)
            .map(|i| {
                json!({"resource_id":i+1,"resource_generation":1,
                "destination_x_px":(i+f-1)%3*640,"destination_y_px":0})
            })
            .collect();
        rows.extend([
            json!({"event":"permit","generation":f,"demand_usec":base+4,"received_usec":base+5}),
            json!({"event":"candidate_placements","candidate_generation":f,"placements":placements}),
            json!({"event":"offer","connection_epoch":1,"content_grant_epoch":2,"output":7,"candidate_generation":f,"submitted_monotonic_usec":base+6}),
            json!({"event":"terminal","connection_epoch":1,"content_grant_epoch":2,"output":7,"candidate_generation":f,"outcome":"presented","kind":2,"reason":0,"observed_monotonic_usec":base+8}),
        ]);
    }
    rows.push(json!({"event":"end","offered":3,"completed":3}));
    for row in &mut rows {
        row["schema"] = 5.into();
    }
    rows
}

#[test]
fn retained_ring_pool_is_copied_once_and_every_frame_places_it_rotated() {
    use xtask::shell_timing::WorkloadMode;
    let metrics = collect_metrics(&encode(&retained_rows()), 3).unwrap();
    assert_eq!(metrics.workload, WorkloadMode::Retained);
    assert_eq!(metrics.retained_resources, Some(3));
    assert_eq!(metrics.uploads.len(), 3);
    assert!(metrics.uploads.iter().all(|u| u.purpose == "retained"));
    assert_eq!(metrics.live_resources.len(), 3);
    assert_eq!(metrics.placements.len(), 3);
    assert_eq!(metrics.placements[1].placements[0].destination_x_px, 640);
    assert_eq!(metrics.placements[2].placements[2].destination_x_px, 640);
    let ring = metrics.ring.unwrap();
    assert_eq!(ring.copies.len(), 3);
    assert_eq!(
        (ring.copies[2].slot, ring.copies[2].slot_generation),
        (0, Some(6))
    );
    assert_eq!(metrics.offers.len(), 3);
}

#[test]
fn retained_ring_journal_refuses_pool_and_placement_substitution() {
    for (row, key, value) in [
        (0, "retained_resources", json!(1)),
        (0, "retained_resources", json!(9)),
        (0, "interval_msec", json!(250)),
        (2, "offer", json!(2)),
        (2, "slot", json!(1)),
        (6, "resource_id", json!(1)),
        (12, "candidate_generation", json!(2)),
        (13, "candidate_generation", json!(2)),
        (11, "demand_usec", json!(32)), // before the last pool release
    ] {
        let mut bad = retained_rows();
        bad[row][key] = value;
        assert!(
            collect_metrics(&encode(&bad), 3).is_err(),
            "accepted row {row} {key}"
        );
    }
    for (key, value) in [
        ("width", json!(641)),
        ("candidate_generation", json!(1)),
        ("resource_generation", json!(2)),
        ("output", json!(8)),
    ] {
        let mut bad = retained_rows();
        bad[5]["upload"][key] = value;
        assert!(collect_metrics(&encode(&bad), 3).is_err(), "accepted {key}");
    }
    for (index, key, value) in [
        (0, "destination_x_px", json!(0)),
        (0, "destination_x_px", json!(-640)),
        (1, "destination_y_px", json!(24)),
        (2, "resource_id", json!(1)),
        (2, "resource_generation", json!(2)),
    ] {
        let mut bad = retained_rows();
        bad[16]["placements"][index][key] = value;
        assert!(collect_metrics(&encode(&bad), 3).is_err(), "accepted {key}");
    }
    let mut bad = retained_rows();
    bad[16]["placements"].as_array_mut().unwrap().pop();
    assert!(collect_metrics(&encode(&bad), 3).is_err());
    let mut bad = retained_rows();
    bad.remove(12); // first frame without placements
    assert!(collect_metrics(&encode(&bad), 3).is_err());
    // A fresh journal cannot carry a pool, nor a retained one a fresh copy.
    let mut bad = rows();
    bad[0]["retained_resources"] = 2.into();
    assert!(collect_metrics(&encode(&bad), 3).is_err());
    let mut bad = retained_rows();
    let copy = rows()[2].clone();
    bad.insert(11, copy);
    assert!(collect_metrics(&encode(&bad), 3).is_err());
}

/// The end record's retire counters are an additive, versioned extension: all
/// three fields at schema 1 or none of them. Partial or other-schema data is
/// malformed, not ignored.
#[test]
fn ring_end_counters_are_exact_or_absent() {
    use xtask::shell_timing::RetireCounters;
    let rows = sdk_rows();
    assert!(
        collect_metrics(&encode(&rows), 3)
            .unwrap()
            .retire_counters
            .is_none()
    );
    let end = rows.len() - 1;
    let counted = |sent: Value, received: Value, schema: Value| {
        let mut rows = sdk_rows();
        rows[end]["retire_counter_schema"] = schema;
        rows[end]["explicit_retires_sent"] = sent;
        rows[end]["predecessor_releases_received"] = received;
        collect_metrics(&encode(&rows), 3)
    };
    assert_eq!(
        counted(json!(2), json!(2), json!(1))
            .unwrap()
            .retire_counters,
        Some(RetireCounters {
            retire_counter_schema: 1,
            explicit_retires_sent: 2,
            predecessor_releases_received: 2,
        })
    );
    assert_eq!(
        counted(json!(0), json!(2), json!(1))
            .unwrap()
            .retire_counters
            .unwrap()
            .explicit_retires_sent,
        0
    );
    for (sent, received, schema) in [
        (json!(0), json!(2), json!(2)),
        (json!(0), json!(2), Value::Null),
        (Value::Null, json!(2), json!(1)),
        (json!(0), Value::Null, json!(1)),
        (json!("0"), json!(2), json!(1)),
        (json!(-1), json!(2), json!(1)),
        (Value::Null, Value::Null, Value::Null),
    ] {
        assert!(
            counted(sent.clone(), received.clone(), schema.clone()).is_err(),
            "{sent} {received} {schema}"
        );
    }
    // An explicit null is not absence, even as the only counter key.
    for key in [
        "retire_counter_schema",
        "explicit_retires_sent",
        "predecessor_releases_received",
    ] {
        let mut rows = sdk_rows();
        rows[end][key] = Value::Null;
        assert!(
            collect_metrics(&encode(&rows), 3).is_err(),
            "lone null {key}"
        );
    }
    let mut rows = sdk_rows();
    rows[end]["retire_counters"] = json!({"retire_counter_schema": 1});
    assert!(
        collect_metrics(&encode(&rows), 3).is_err(),
        "unknown end key"
    );
}

#[test]
fn early_demand_still_requires_the_exact_settled_image_and_permit() {
    let mut early = sdk_rows();
    early[2]["offer_queued_usec"] = 101.into();
    early[5]["demand_usec"] = 101.into();
    for received in [101, 103, 105] {
        early[5]["received_usec"] = received.into();
        assert!(collect_metrics(&encode(&early), 3).is_ok());
    }
    early[5]["received_usec"] = 101.into();
    for (row, field, value) in [
        (2, "offer_queued_usec", 100),
        (5, "generation", 2),
        (5, "demand_usec", 100),
        (6, "submitted_monotonic_usec", 102),
        (3, "resource_id", 2),
    ] {
        let mut bad = early.clone();
        bad[row][field] = value.into();
        assert!(collect_metrics(&encode(&bad), 3).is_err(), "{field}");
    }
    early[2]
        .as_object_mut()
        .unwrap()
        .remove("offer_queued_usec");
    assert!(collect_metrics(&encode(&early), 3).is_err());
}

/// Five frames of a retirement-journalling arm at 10 ms spacing. `queued`
/// is the candidate: each frame from 3 consumes the demand queued with the
/// retirement after the previous terminal. Otherwise it is the matched
/// control, demanding after each offer. `permit_first` puts every queued
/// permit's arrival ahead of the release it shares a publication with.
fn retire_rows(queued: bool, permit_first: bool) -> Vec<Value> {
    const N: u64 = 5;
    let schedule = if queued { "with_retire" } else { "after_offer" };
    let mut rows = vec![
        json!({"event":"start","frames":N,"wire":"files","source":"owned_ring","probe_bytes":0,"workload":"fresh","ring_slots":2,"demand":schedule}),
        json!({"event":"ring_ready","connection_epoch":1,"content_grant_epoch":2,"channel":3,"ring":4,"ring_generation":1,"slots":2,"pixel_bytes":184320,"admitted_usec":null,"ready_usec":2}),
    ];
    for f in 1..=N {
        let base = f * 10_000;
        let (id, generation) = ((f - 1) % 2 + 1, (f - 1) / 2 + 1);
        // A queued demand was sent 1800 µs before this frame's fill.
        let (demand, received) = match (queued && f >= 3, permit_first) {
            (false, _) => (base + 2, base + 5),
            (true, true) => (base - 1800, base - 1700),
            (true, false) => (base - 1800, base + 4),
        };
        rows.extend([
            json!({"event":"ring_offer","offer":f,"slot":0,"slot_generation":null,"fill_start_usec":base,"offer_queued_usec":base+2,
                "upload":{"connection_epoch":1,"content_grant_epoch":2,"output":7,"candidate_generation":f,
                    "resource_id":id,"resource_generation":generation,"width":1920,"height":24,"total_bytes":184320,"begin_usec":base+1}}),
            json!({"event":"ring_accepted","offer":f,"resource_id":id,"resource_generation":generation,"accepted_usec":base+3}),
            json!({"event":"slot_released","offer":f,"slot":0,"slot_generation":null,
                "resource_id":id,"resource_generation":generation,"released_usec":base+4}),
            json!({"event":"due_permit","generation":f,"permit_id":f+40,"demand_usec":demand,"received_usec":received,"ttl_msec":2}),
            json!({"event":"offer","connection_epoch":1,"content_grant_epoch":2,"output":7,"candidate_generation":f,"submitted_monotonic_usec":base+6}),
            json!({"event":"terminal","connection_epoch":1,"content_grant_epoch":2,"output":7,"candidate_generation":f,"outcome":"presented","kind":2,"reason":0,"observed_monotonic_usec":base+8000}),
        ]);
        if f >= 2 {
            let (old, old_generation) = ((f - 2) % 2 + 1, (f - 2) / 2 + 1);
            let last = f == N;
            rows.extend([
                json!({"event":"retire_demand","resource_id":old,"resource_generation":old_generation,"retire_usec":base+8100,
                    "next_generation":if last { Value::Null } else { (f+1).into() },
                    "demand_usec":if last || !queued { Value::Null } else { (base+8200).into() }}),
                json!({"event":"predecessor_released","resource_id":old,"resource_generation":old_generation,"released_usec":base+9000}),
            ]);
        }
    }
    rows.push(
        json!({"event":"end","offered":N,"completed":N,"retire_counter_schema":1,
        "explicit_retires_sent":N-1,"predecessor_releases_received":N-1}),
    );
    for row in &mut rows {
        row["schema"] = 7.into();
    }
    rows
}

fn index(rows: &[Value], event: &str, nth: usize) -> usize {
    rows.iter()
        .enumerate()
        .filter(|(_, row)| row["event"] == event)
        .nth(nth)
        .unwrap_or_else(|| panic!("no {event} #{nth}"))
        .0
}

fn set(rows: &mut [Value], event: &str, nth: usize, field: &str, value: Value) {
    let row = index(rows, event, nth);
    rows[row][field] = value;
}

#[test]
fn demand_with_retire_accepts_either_reply_order_and_reports_its_evidence() {
    use xtask::shell_timing::Demand;
    for permit_first in [false, true] {
        let metrics = collect_metrics(&encode(&retire_rows(true, permit_first)), 5).unwrap();
        let ring = metrics.ring.unwrap();
        assert_eq!(ring.demand, Some(Demand::WithRetire));
        assert_eq!(ring.retirements.len(), 4);
        assert_eq!(ring.permit_ttl_msec, [2; 5]);
        let last = ring.retirements.last().unwrap();
        assert_eq!((last.next_generation, last.demand_usec), (None, None));
        // Frame 3 reuses resource 1; its fill follows that exact release.
        assert_eq!(ring.retirements[0].released_usec, 29_000);
        assert_eq!(ring.copies[2].fill_start_usec, 30_000);
        assert_eq!(metrics.permits[2].demand_usec, 28_200);
        assert_eq!(
            metrics.permits[2].received_usec < ring.retirements[0].released_usec,
            permit_first
        );
        assert_eq!(metrics.retire_counters.unwrap().explicit_retires_sent, 4);
    }
}

#[test]
fn the_matched_control_journals_the_same_records_and_demands_after_each_offer() {
    use xtask::shell_timing::Demand;
    let control = retire_rows(false, false);
    let candidate = retire_rows(true, false);
    let events = |rows: &[Value]| -> Vec<String> {
        rows.iter().map(|row| row["event"].to_string()).collect()
    };
    assert_eq!(events(&control), events(&candidate));
    let metrics = collect_metrics(&encode(&control), 5).unwrap();
    let ring = metrics.ring.unwrap();
    assert_eq!(ring.demand, Some(Demand::AfterOffer));
    assert_eq!(ring.retirements.len(), 4);
    assert!(ring.retirements.iter().all(|r| r.demand_usec.is_none()));
    assert_eq!(ring.retirements[0].next_generation, Some(3));
    assert_eq!(metrics.permits[2].demand_usec, 30_002);
    // Neither arm can pass under the other's declaration.
    for (mut rows, label) in [(control.clone(), "with_retire"), (candidate, "after_offer")] {
        rows[0]["demand"] = label.into();
        assert!(
            collect_metrics(&encode(&rows), 5).is_err(),
            "relabelled as {label}"
        );
    }
    // The control never queues, and its demand cannot precede its own offer.
    let mut queued = control.clone();
    set(
        &mut queued,
        "retire_demand",
        0,
        "demand_usec",
        28_200.into(),
    );
    assert!(collect_metrics(&encode(&queued), 5).is_err());
    let mut before_offer = control.clone();
    set(
        &mut before_offer,
        "due_permit",
        2,
        "demand_usec",
        30_001.into(),
    );
    assert!(collect_metrics(&encode(&before_offer), 5).is_err());
    let mut expired = control;
    set(
        &mut expired,
        "offer",
        2,
        "submitted_monotonic_usec",
        32_002.into(),
    );
    assert!(collect_metrics(&encode(&expired), 5).is_err());
}

#[test]
fn an_unmapped_warmup_queues_nothing_until_an_offer_used_the_control_ring() {
    // Frames 1 and 2 predate the cutover: no offer_queued_usec, demand after
    // settlement, and the retirement after frame 2 queues no demand.
    let mut warm = retire_rows(true, false);
    for nth in 0..2 {
        let row = index(&warm, "ring_offer", nth);
        warm[row]
            .as_object_mut()
            .unwrap()
            .remove("offer_queued_usec");
        let base = (nth as u64 + 1) * 10_000;
        set(
            &mut warm,
            "due_permit",
            nth,
            "demand_usec",
            (base + 4).into(),
        );
    }
    let still_queued = warm.clone();
    assert!(
        collect_metrics(&encode(&still_queued), 5).is_err(),
        "an unmapped frame queued a demand"
    );
    set(&mut warm, "retire_demand", 0, "demand_usec", Value::Null);
    set(&mut warm, "due_permit", 2, "demand_usec", 30_002.into());
    set(&mut warm, "due_permit", 2, "received_usec", 30_005.into());
    let ring = collect_metrics(&encode(&warm), 5).unwrap().ring.unwrap();
    assert_eq!(ring.retirements[0].demand_usec, None);
    assert_eq!(ring.retirements[1].demand_usec, Some(38_200));
    // A serial demand may not precede that unmapped frame's settlement.
    set(&mut warm, "due_permit", 0, "demand_usec", 10_003.into());
    assert!(collect_metrics(&encode(&warm), 5).is_err());
}

#[test]
fn demand_with_retire_refuses_every_broken_dependency() {
    let good = retire_rows(true, false);
    assert!(collect_metrics(&encode(&good), 5).is_ok());
    // (record, occurrence, field, value, what the change breaks)
    let cases: &[(&str, usize, &str, Value, &str)] = &[
        (
            "ring_offer",
            2,
            "fill_start_usec",
            28_999.into(),
            "fill before the exact release",
        ),
        (
            "predecessor_released",
            0,
            "resource_id",
            2.into(),
            "release of another resource",
        ),
        (
            "predecessor_released",
            0,
            "resource_generation",
            2.into(),
            "release of another generation",
        ),
        (
            "predecessor_released",
            0,
            "released_usec",
            28_199.into(),
            "release before the queued demand",
        ),
        (
            "predecessor_released",
            3,
            "released_usec",
            58_099.into(),
            "last release before its retirement",
        ),
        (
            "retire_demand",
            0,
            "resource_id",
            2.into(),
            "retirement of the displayed resource",
        ),
        (
            "retire_demand",
            0,
            "retire_usec",
            27_999.into(),
            "retirement before presentation",
        ),
        (
            "retire_demand",
            0,
            "demand_usec",
            28_099.into(),
            "demand queued before its retirement",
        ),
        (
            "retire_demand",
            0,
            "next_generation",
            4.into(),
            "demand for the wrong frame",
        ),
        (
            "retire_demand",
            0,
            "next_generation",
            Value::Null,
            "demand without a named frame",
        ),
        (
            "retire_demand",
            0,
            "demand_usec",
            Value::Null,
            "mapped frame that queued nothing",
        ),
        (
            "retire_demand",
            3,
            "next_generation",
            6.into(),
            "demand for a frame past the end",
        ),
        (
            "retire_demand",
            3,
            "demand_usec",
            58_200.into(),
            "demand queued on the last frame",
        ),
        (
            "due_permit",
            2,
            "demand_usec",
            28_201.into(),
            "permit for another demand",
        ),
        (
            "due_permit",
            2,
            "demand_usec",
            30_002.into(),
            "queued demand replaced by a later one",
        ),
        (
            "due_permit",
            2,
            "generation",
            4.into(),
            "permit for another frame",
        ),
        (
            "due_permit",
            2,
            "permit_id",
            0.into(),
            "permit without identity",
        ),
        (
            "due_permit",
            2,
            "ttl_msec",
            0.into(),
            "permit without a lifetime",
        ),
        (
            "due_permit",
            2,
            "ttl_msec",
            1.into(),
            "prefilled permit already old at submission",
        ),
        (
            "due_permit",
            2,
            "received_usec",
            28_199.into(),
            "permit before its demand",
        ),
        (
            "due_permit",
            2,
            "received_usec",
            30_007.into(),
            "candidate before its permit",
        ),
        (
            "due_permit",
            0,
            "demand_usec",
            10_001.into(),
            "first demand before its offer was queued",
        ),
        (
            "offer",
            2,
            "submitted_monotonic_usec",
            30_003.into(),
            "candidate before slot release",
        ),
        (
            "offer",
            2,
            "submitted_monotonic_usec",
            30_200.into(),
            "candidate at the instant of expiry",
        ),
        (
            "ring_accepted",
            2,
            "resource_generation",
            1.into(),
            "status for the retired generation",
        ),
        (
            "slot_released",
            2,
            "offer",
            2.into(),
            "slot release of another offer",
        ),
        (
            "end",
            0,
            "explicit_retires_sent",
            5.into(),
            "uncounted retirement",
        ),
        (
            "end",
            0,
            "predecessor_releases_received",
            3.into(),
            "unconfirmed release",
        ),
    ];
    for (event, nth, field, value, why) in cases {
        let mut bad = good.clone();
        set(&mut bad, event, *nth, field, value.clone());
        assert!(collect_metrics(&encode(&bad), 5).is_err(), "{why}");
    }
    // One microsecond inside the lifetime is still live.
    let mut edge = good;
    set(
        &mut edge,
        "offer",
        2,
        "submitted_monotonic_usec",
        30_199.into(),
    );
    collect_metrics(&encode(&edge), 5).expect("a candidate one microsecond inside the lifetime");
}

#[test]
fn retirement_records_stay_out_of_every_other_arm() {
    // The arm is declared, never inferred, and exists only at schema 7.
    let good = retire_rows(true, false);
    let mut undeclared = good.clone();
    undeclared[0].as_object_mut().unwrap().remove("demand");
    assert!(collect_metrics(&encode(&undeclared), 5).is_err());
    let mut raw = good.clone();
    for row in &mut raw {
        row["schema"] = 5.into();
    }
    assert!(collect_metrics(&encode(&raw), 5).is_err());
    let mut unknown = good.clone();
    unknown[0]["demand"] = "with_release".into();
    assert!(collect_metrics(&encode(&unknown), 5).is_err());
    // A declared arm cannot fall back to the plain permit, drop or reorder
    // a record, or omit its counters.
    let mut plain = good.clone();
    let row = index(&plain, "due_permit", 2);
    plain[row] = json!({"schema":7,"event":"permit","generation":3,"demand_usec":28_200,"received_usec":30_004});
    assert!(collect_metrics(&encode(&plain), 5).is_err());
    for event in ["retire_demand", "predecessor_released"] {
        let mut missing = good.clone();
        missing.remove(index(&missing, event, 1));
        assert!(collect_metrics(&encode(&missing), 5).is_err(), "{event}");
    }
    let mut swapped = good.clone();
    let row = index(&swapped, "retire_demand", 1);
    swapped.swap(row, row + 1);
    assert!(collect_metrics(&encode(&swapped), 5).is_err());
    let mut uncounted = good;
    let end = uncounted.last_mut().unwrap().as_object_mut().unwrap();
    for key in [
        "retire_counter_schema",
        "explicit_retires_sent",
        "predecessor_releases_received",
    ] {
        end.remove(key);
    }
    assert!(collect_metrics(&encode(&uncounted), 5).is_err());
    // The historical journal is unchanged and reports no retirement evidence.
    let ring = collect_metrics(&encode(&sdk_rows()), 3)
        .unwrap()
        .ring
        .unwrap();
    assert!(
        ring.demand.is_none() && ring.retirements.is_empty() && ring.permit_ttl_msec.is_empty()
    );
}

#[test]
fn matched_control_binds_demand_to_its_upload_and_waits_for_both_results() {
    use xtask::shell_timing::collect_matched_early_metrics;
    let mut rows = sdk_rows();
    for generation in 1..=3 {
        let permit = 5 + 6 * (generation - 1);
        rows[permit]["demand_usec"] = (100 * generation + 1).into();
    }
    assert!(collect_metrics(&encode(&rows), 3).is_err());
    for received in [101, 105] {
        rows[5]["received_usec"] = received.into();
        assert!(collect_matched_early_metrics(&encode(&rows), 3).is_ok());
    }
    for (index, field, value) in [
        (5, "demand_usec", 100),
        (5, "demand_usec", 103),
        (5, "received_usec", 100),
        (5, "generation", 2),
        (3, "resource_id", 2),
        (6, "submitted_monotonic_usec", 102),
    ] {
        let mut invalid = rows.clone();
        invalid[index][field] = value.into();
        assert!(
            collect_matched_early_metrics(&encode(&invalid), 3).is_err(),
            "{field}"
        );
    }
}
