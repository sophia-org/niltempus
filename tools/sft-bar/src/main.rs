//! CPU-only matched reference: unchanged fill/ring/scene, explicit r10 or SFT.
use sophia_image_producer::ResourceStatusKind;
use sophia_shell_client::{
    IMAGE_CAPABILITY_OWNED_RING, ImageChannelState, ProducerRoleBounds, RingOfferState, RingUpload,
    ShellClientError, ShellClientOptions, ShellConnection, ShellImageConfig,
};
use sophia_shell_protocol::*;
use std::{
    io::Read,
    os::{fd::FromRawFd, unix::net::UnixStream},
    time::{Duration, Instant},
};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
const WAIT: Duration = Duration::from_secs(5);
#[path = "../../gpu-bar/historical/src/shell_timing_peer/journal.rs"]
#[allow(dead_code)]
mod journal;
use journal::{Event, RetireCounters, Upload};
mod legacy;
mod prepare_log;
mod ring_journal;
mod sft;
mod wire;
use wire::Wire;

#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
struct Config {
    wire: String,
    source: String,
    producer: String,
    ring_slots: u8,
    output: u64,
    frames: u64,
    height: u32,
    hold_msec: u64,
    #[serde(default = "default_frame_transactions")]
    frame_transactions: bool,
    #[serde(default)]
    matched_early: bool,
    #[serde(default)]
    terminal_only: bool,
    #[serde(default)]
    lean: bool,
}
fn default_frame_transactions() -> bool {
    cfg!(feature = "experimental-frame-transactions")
}

impl Config {
    fn parse(text: &str) -> Result<Self> {
        let config: Self = serde_json::from_str(text)?;
        if config.wire != "files"
            || config.source != "owned_ring"
            || config.producer != "cpu"
            || config.ring_slots != 2
            || config.output == 0
            || !(1..=10000).contains(&config.frames)
            || !(1..=512).contains(&config.height)
            || config.hold_msec > 600000
            || (config.frame_transactions && !cfg!(feature = "experimental-frame-transactions"))
            || (config.terminal_only && !config.frame_transactions)
            || (config.lean && !config.terminal_only)
        {
            return Err(
                "requires bounded CPU/two-slot/files workload and explicit SFT build permission"
                    .into(),
            );
        }
        Ok(config)
    }
}

fn byte_len(width: u32, height: u32) -> Option<u64> {
    u64::from(width)
        .checked_mul(u64::from(height))?
        .checked_mul(4)
}

fn fill_cpu(bytes: &mut [u8], frame: u64) {
    let (pixels, remainder) = bytes.as_chunks_mut::<4>();
    assert!(remainder.is_empty());
    let shade = (frame % 128) as u32;
    let bgra = 0xff00_0000 | (shade * 0x0001_0101);
    pixels.fill(bgra.to_le_bytes());
}

fn resource_for_frame(frame: u64) -> ContentResourceId {
    ContentResourceId {
        id: (frame - 1) % 2 + 1,
        generation: (frame - 1) / 2 + 1,
    }
}
// QEMU comparison peer. All deadlines share the origin taken after startup.
fn pace_generation(origin: rustix::time::Timespec, generation: u64) -> Result<()> {
    if generation == 1 {
        return Ok(());
    }
    // Configuration caps frames at 10,000. Divide after multiplying so that
    // generation 61 lands exactly one second after generation 1.
    let offset = Duration::from_nanos((generation - 1) * 1_000_000_000 / 60);
    let deadline = origin
        .checked_add(rustix::time::Timespec::try_from(offset)?)
        .ok_or("QEMU cadence deadline overflow")?;
    loop {
        match rustix::thread::clock_nanosleep_absolute(rustix::time::ClockId::Monotonic, &deadline)
        {
            Err(rustix::io::Errno::INTR) => continue,
            result => return Ok(result?),
        }
    }
}

fn clock_usec() -> u64 {
    let t = rustix::time::clock_gettime(rustix::time::ClockId::Monotonic);
    u64::try_from(t.tv_sec).unwrap() * 1_000_000 + u64::try_from(t.tv_nsec).unwrap() / 1000
}
static SCHEMA: std::sync::OnceLock<u8> = std::sync::OnceLock::new();
enum Record {
    Shared(u8, Event<'static>),
    Ring(u8, ring_journal::Event<'static>),
    Frame(sft::Event),
}
impl Record {
    fn write(self) -> Result<()> {
        let mut output = std::io::stdout().lock();
        match self {
            Self::Shared(schema, e) => journal::write(&mut output, schema, e)?,
            Self::Ring(schema, e) => {
                // Preparation and upload describe the same fill. Derive both
                // from the one bounded record, at the same drain boundary.
                prepare_log::write_offer(&mut std::io::stderr(), &e)?;
                ring_journal::write(&mut output, e, schema)?;
            }
            Self::Frame(e) => sft::write_event(e, &mut output)?,
        }
        Ok(())
    }
}
thread_local! {
    static JOURNAL: std::cell::RefCell<Option<Vec<Record>>> = const { std::cell::RefCell::new(None) };
}
fn record(event: Record) -> Result<()> {
    JOURNAL.with_borrow_mut(|journal| match journal {
        None => event.write(),
        Some(rows) if rows.len() < rows.capacity() => {
            rows.push(event);
            Ok(())
        }
        Some(_) => Err("frame journal capacity exceeded".into()),
    })
}
fn emit(schema: u8, event: Event<'static>) -> Result<()> {
    record(Record::Shared(schema, event))
}
fn emit_ring(schema: u8, event: ring_journal::Event<'static>) -> Result<()> {
    record(Record::Ring(schema, event))
}
fn run() -> Result<()> {
    let path = std::env::var_os("SOPHIA_SHELL_CONFIG").ok_or("missing configuration")?;
    let mut text = String::new();
    std::fs::File::open(path)?
        .take(4097)
        .read_to_string(&mut text)?;
    if text.len() > 4096 {
        return Err("configuration too large".into());
    }
    let config = Config::parse(&text)?;
    let _ = SCHEMA.set(if config.frame_transactions {
        sft::SCHEMA
    } else {
        ring_journal::SCHEMA
    });
    let socket = std::env::var_os("SOPHIA_SHELL_9P_SOCKET").ok_or("missing file endpoint")?;
    let (mut wire, _relay) =
        Wire::connect(config.frame_transactions, config.terminal_only, config.lean)?;
    eprintln!("cpu_bar schema=1 source=owned_ring producer=cpu_shm fill=shade_mod128_a255");
    run_connected(&mut wire, &config, &socket)
}

fn run_connected(wire: &mut Wire, config: &Config, socket: &std::ffi::OsStr) -> Result<()> {
    if config.lean {
        // The events re-arm rides with the next commit instead of waking the host alone.
        wire.client.set_deferred_event_reads(true)?;
    }
    let ShellContentRecord::Limits(limits) = wire.receive()? else {
        return Err("missing limits".into());
    };
    let ShellContentRecord::OutputFacts(facts) = wire.receive()? else {
        return Err("missing facts".into());
    };
    let output = facts
        .outputs
        .iter()
        .find(|o| o.output.id == config.output)
        .ok_or("output absent")?;
    let grant = limits.grant;
    if facts.grant != grant
        || facts.facts_generation == 0
        || output.output.generation == 0
        || limits.max_resource_ids < 2
    {
        return Err("stale facts or insufficient resources".into());
    }
    wire.send(
        1,
        &[ShellContentRecord::AllocationRequest(
            ContentAllocationRequest {
                grant,
                output: output.output,
                allocation_request_id: 1,
                operation: 1,
                role: 1,
                edge: 1,
                prior: ContentAllocationId::default(),
                parent: ContentAllocationId::default(),
                parent_presentation_epoch: 0,
                anchor_parent_rect: ContentPixelRect::default(),
                desired_width: output.local_width,
                desired_height: config.height,
                margins: ContentMargins::default(),
            },
        )],
    )?;
    let ShellContentRecord::AllocationResult(allocation) = wire.receive()? else {
        return Err("missing allocation".into());
    };
    if allocation.status != 1
        || allocation.grant != grant
        || allocation.output != output.output
        || allocation.allocation_request_id != 1
        || allocation.pixel.width != output.local_width
        || allocation.pixel.height != config.height
    {
        return Err("allocation refused, misattributed or changed size".into());
    }
    let length =
        byte_len(allocation.pixel.width, allocation.pixel.height).ok_or("pixel length overflow")?;
    if length > 4 * 1024 * 1024 {
        return Err("frame exceeds initial SFT byte bound".into());
    }
    wire.enable_image(socket, &limits, length)?;
    wire.wait_ready()?;
    let identity = wire
        .client
        .image_adapter()
        .and_then(|a| a.ring_identity())
        .ok_or("ring has no identity")?;
    emit_ring(
        if config.frame_transactions {
            sft::SCHEMA
        } else {
            7
        },
        ring_journal::Event::Start {
            frames: config.frames,
            wire: "files",
            probe_bytes: 0,
            source: "owned_ring",
            workload: "fresh",
            ring_slots: 2,
        },
    )?;
    emit_ring(
        if config.frame_transactions {
            sft::SCHEMA
        } else {
            7
        },
        ring_journal::Event::RingReady {
            connection_epoch: identity.connection_epoch,
            content_grant_epoch: identity.content_grant_epoch,
            channel: identity.channel_generation,
            ring: identity.ring,
            ring_generation: identity.generation,
            slots: 2,
            pixel_bytes: length,
            admitted_usec: None,
            ready_usec: clock_usec(),
        },
    )?;
    let deadline = Instant::now() + WAIT;
    while !wire.client.uses_control_ring() {
        wire.client.poll_io()?;
        if wire.client.uses_control_ring() {
            break;
        }
        let remaining = deadline.saturating_duration_since(Instant::now());
        if remaining.is_zero() {
            return Err("mapped control cutover timed out".into());
        }
        wire.client.wait_for_io(remaining)?;
    }
    eprintln!(
        "panel_control_ring revision={} active=true",
        if config.frame_transactions { 13 } else { 10 }
    );
    let mut stream = if config.frame_transactions {
        Some(sft::Peer::open(
            &mut wire.client,
            grant,
            output.output,
            &allocation,
            facts.facts_generation,
        )?)
    } else {
        None
    };
    if config.matched_early {
        JOURNAL.set(Some(Vec::with_capacity(
            7 * usize::try_from(config.frames)?,
        )));
    }
    let mut counters = RetireCounters::new();
    let origin = rustix::time::clock_gettime(rustix::time::ClockId::Monotonic);
    for generation in 1..=config.frames {
        pace_generation(origin, generation)?;
        if let Some(stream) = &mut stream {
            stream.frame(&mut wire.client, generation, &allocation, &mut counters)?;
        } else {
            legacy::frame(
                wire,
                grant,
                &allocation,
                output.output,
                facts.facts_generation,
                generation,
                config.matched_early,
                &mut counters,
            )?;
        }
    }
    if let Some(stream) = &mut stream {
        stream.close(&mut wire.client, config.frames)?;
    }
    if let Some(records) = JOURNAL.take() {
        let expected = if config.frame_transactions {
            config.frames * (if config.terminal_only { 6 } else { 7 })
        } else {
            config.frames * 6
        };
        if records.len() as u64 != expected {
            return Err("incomplete frame journal".into());
        }
        std::thread::sleep(Duration::from_millis(250));
        eprintln!("frame_journal_dump usec={}", clock_usec());
        for event in records {
            event.write()?;
        }
    }
    emit(
        if config.frame_transactions {
            sft::SCHEMA
        } else {
            7
        },
        Event::End {
            offered: config.frames,
            completed: config.frames,
            retire: Some(counters),
        },
    )?;
    std::thread::sleep(Duration::from_millis(config.hold_msec));
    Ok(())
}
fn main() {
    if let Err(error) = run() {
        let _ = journal::write(
            &mut std::io::stdout().lock(),
            *SCHEMA.get().unwrap_or(&7),
            Event::Failed {
                error: &error.to_string(),
            },
        );
        std::process::exit(1);
    }
}
#[cfg(all(test, feature = "experimental-frame-transactions"))]
#[path = "../tests/support/sft_owner/mod.rs"]
mod sft_owner;
#[cfg(test)]
#[path = "../tests/support/config.rs"]
mod tests;
