//! Exercise the real mapped peer with independent stdout and stderr captures.
use std::process::Command;

#[test]
fn preparation_follows_the_journal_boundary() {
    const CHILD: &str = "SFT_BAR_RECEIPT_TEST";
    if let Ok(flags) = std::env::var(CHILD) {
        let (revision, mode) = flags.split_once('/').unwrap();
        let sft = revision == "13";
        super::run_with_journal(24, sft, sft, sft, mode == "deferred");
        return;
    }

    for revision in [10, 13] {
        for mode in ["streaming", "deferred"] {
            let result = Command::new(std::env::current_exe().unwrap())
                .args([
                    "--exact",
                    "sft_owner::receipts::preparation_follows_the_journal_boundary",
                    "--nocapture",
                ])
                .env(CHILD, format!("{revision}/{mode}"))
                .output()
                .unwrap();
            let log = String::from_utf8(result.stderr).unwrap();
            assert!(result.status.success(), "{revision}/{mode} {log}");
            let mut dumped = false;
            let mut receipts = Vec::new();
            for line in log.lines() {
                if line.starts_with("frame_journal_dump ") {
                    assert!(!dumped);
                    dumped = true;
                }
                if line.starts_with("gpu_bar_prepare ") {
                    assert_eq!(dumped, mode == "deferred", "{revision}/{mode} {log}");
                    receipts.push(line);
                }
            }
            assert_eq!(dumped, mode == "deferred");
            let journal = String::from_utf8(result.stdout).unwrap();
            let offers: Vec<_> = journal
                .lines()
                .filter_map(|line| serde_json::from_str::<serde_json::Value>(line).ok())
                .filter(|row| row["event"] == "ring_offer")
                .collect();
            assert_eq!(offers.len(), 4, "{journal}");
            assert_eq!(receipts.len(), 4, "{log}");
            for (receipt, offer) in receipts.into_iter().zip(offers) {
                let data = &offer["upload"];
                assert_eq!(
                    receipt,
                    format!(
                        "gpu_bar_prepare schema=1 arm=owned_ring generation={} resource_id={} start_usec={} end_usec={}",
                        data["candidate_generation"],
                        data["resource_id"],
                        offer["fill_start_usec"],
                        data["begin_usec"]
                    )
                );
            }
        }
    }
}
