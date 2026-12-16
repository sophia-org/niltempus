//! Work counts for the x86-64 Linux guest reference, independent of host speed.
//! Only use a lossless peer-filtered sys_exit trace after the frame, release
//! and clock checks pass. See the README for the accompanying window file.
use std::{fs, path::PathBuf};

#[derive(Debug, Default)]
struct Counts {
    empty: usize,
    hints: usize,
    writes: usize,
    before: bool,
    after: bool,
}

fn measure(trace: &str, window: &str) -> Counts {
    let mut fields = window.split_whitespace();
    let pid = fields.next().unwrap().parse::<u32>().unwrap();
    let start = fields.next().unwrap().parse::<u64>().unwrap();
    let end = fields.next().unwrap().parse::<u64>().unwrap();
    assert!(pid > 0 && start < end && fields.next().is_none());
    let mut counts = Counts::default();
    for line in trace.lines().filter(|l| l.contains("sys_exit:")) {
        let (prefix, result) = line.split_once(": sys_exit: NR ").unwrap();
        let (call, ret) = result.split_once(" = ").unwrap();
        let task = prefix.split_whitespace().next().unwrap();
        assert_eq!(
            task.rsplit_once('-').unwrap().1.parse::<u32>().unwrap(),
            pid
        );
        let timestamp = prefix.split_whitespace().last().unwrap();
        let (sec, us) = timestamp.split_once('.').unwrap();
        assert_eq!(us.len(), 6);
        let time = sec.parse::<u64>().unwrap() * 1_000_000 + us.parse::<u64>().unwrap();
        if time < start {
            counts.before = true;
        } else if time >= end {
            counts.after = true;
        } else {
            match (call, ret) {
                ("45", "-11") => counts.empty += 1,
                ("45", "1") => counts.hints += 1,
                ("1" | "20", _) => counts.writes += 1,
                _ => {}
            }
        }
    }
    counts
}

impl Counts {
    fn within_budget(&self, frames: usize) -> bool {
        // Allow one extra probe per frame for different wake interleavings.
        self.before
            && self.after
            && self.hints >= frames
            && self.empty <= 4 * frames
            && self.writes == 0
    }
}

#[test]
fn rejects_missing_coverage_extra_reads_and_live_logging() {
    let exit = |t, call| format!("panel-24 [000] ..... 1.{t:06}: sys_exit: NR {call}\n");
    let check = |s: &str| measure(s, "24 1000010 1000020").within_budget(1);
    let bracket = |events: &str| exit(9, "1 = 1") + events + &exit(20, "1 = 1");
    assert!(!check(&bracket("")));
    let hint = exit(10, "45 = 1");
    assert!(!check(&hint));
    assert!(check(&bracket(&hint)));
    for call in ["1 = 78", "20 = 78"] {
        assert!(!check(&bracket(&(hint.clone() + &exit(19, call)))));
    }
    let probe = exit(15, "45 = -11");
    assert!(check(&bracket(&(hint.clone() + &probe.repeat(4)))));
    assert!(!check(&bracket(&(hint + &probe.repeat(5)))));
}

#[test]
#[ignore = "requires a verified 2,000-frame mapped-panel guest trace"]
fn mapped_producer_work_budget() {
    let base = PathBuf::from(std::env::var_os("PANEL_TRACE_BASE").expect("set PANEL_TRACE_BASE"));
    let trace = fs::read_to_string(base.with_extension("trace")).unwrap();
    let window = fs::read_to_string(base.with_extension("args")).unwrap();
    let counts = measure(&trace, &window);
    assert!(counts.within_budget(2_000), "{counts:?}");
}
