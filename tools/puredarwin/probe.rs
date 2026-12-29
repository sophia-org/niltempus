//! Check the prerequisites for a protected WM. No role is granted here.
use sophia_config::{ConfigGeneration, DesktopAuthority, load_prepared_desktop_profile};
use sophia_runtime::{
    LaunchChannel, ProcessLaunchSpec, ProcessSupervisor, ProcessSupervisorError,
    ProtectionDomainRole, ProtectionDomainSpec, SupervisedProcessKind,
};
use std::{io::Read, path::Path};

fn check_refusal(binary: &Path, protected: bool) {
    let mut spec = ProcessLaunchSpec::new(binary);
    if protected {
        spec = spec.protection_domain(
            ProtectionDomainSpec::bubblewrap([ProtectionDomainRole::SpatialPolicy]).unwrap(),
        );
    }
    let kind = SupervisedProcessKind::WindowManager;
    let mut supervisor = ProcessSupervisor::new(kind, spec);
    let (mut owner, channel) = LaunchChannel::reserve(1).unwrap();
    let error = supervisor.start_with_launch_channel(channel).unwrap_err();
    match (&error, protected) {
        (ProcessSupervisorError::ProtectedLaunchRequired, false) => (),
        (ProcessSupervisorError::ProtectionDomainFailed { process, message }, true)
            if *process == kind && message == r#"InvalidBubblewrap("/usr/bin/bwrap")"# =>
        {
            ()
        }
        _ => panic!("unexpected launch result {error:?}"),
    }
    assert!(supervisor.child_id().is_none());
    assert!(supervisor.protection_evidence().is_none());
    owner.set_nonblocking(true).unwrap();
    assert_eq!(owner.read(&mut [0]).unwrap(), 0);
    println!("WM refused {error:?}, child channel closed");
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = std::env::args_os().collect();
    let [_, command, path] = args.as_slice() else {
        panic!("expected policy PROFILE or launch BINARY");
    };
    if command == "policy" {
        let prepared =
            load_prepared_desktop_profile(Some(path.as_ref()), ConfigGeneration::INITIAL)?;
        let candidates = &prepared.candidates;
        assert_eq!(candidates.output.named.len(), 1);
        assert_eq!(candidates.output.named[0].policy_key, Some(1));
        assert_eq!(candidates.shortcut.bindings.len(), 7);
        let session = &candidates.session;
        assert!(session.excluded_gpus.is_empty() && session.applications.is_empty());
        assert!(session.components.shell_components.is_empty());
        let wm = session.components.window_manager.as_ref().unwrap();
        assert_eq!(wm.executable, Path::new("/hagia"));
        println!("schema 1\npolicy {{");
        for value in &prepared.profile.candidates[&DesktopAuthority::Policy].values {
            println!("    {}", value.encoded);
        }
        println!("}}");
    } else {
        assert_eq!(command, "launch");
        let binary = Path::new(path);
        assert!(binary.is_absolute() && binary.is_file());
        assert!(!Path::new("/usr/bin/bwrap").try_exists()?);
        check_refusal(binary, false);
        check_refusal(binary, true);
    }
    Ok(())
}
