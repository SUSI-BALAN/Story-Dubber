# Windows Diagnostics

## Prior incident record

The user reported a Windows `IRQL_NOT_LESS_OR_EQUAL (0xA)` bugcheck displayed against `ntoskrnl.exe`, plus Realtek 8852BE Wi-Fi events 5002/5006, NDIS 10317, NVIDIA `nvlddmkm` event 153, and bugcheck event 1001. A minidump was reported at `C:\Windows\Minidump\121826-10390-01.dmp`. Earlier Story-Dubber diagnostics reportedly reached 15.3/15.8 GB RAM and had multiple desktop instances.

This workspace audit did not access the minidump or Windows event logs. It does not establish that Story-Dubber caused the crash, that `ntoskrnl.exe` is the faulty component, or that any named driver or hardware part caused it. Application memory pressure is a separate stability concern; the application changes here cannot repair or rule out a Windows driver/hardware fault.

## Safe evidence to collect if the issue recurs

- Record the exact local time, what the laptop was doing, whether Story-Dubber was open, the active job, and the live `/api/resource-status` values immediately before the failure if the system remains responsive.
- Preserve the dump and Windows event records. Do not overwrite the existing dump or `output/desktop-launch.log` while collecting app diagnostics.
- In Event Viewer, export the System log entries around the bugcheck time, including bugcheck 1001, NDIS, Realtek, and NVIDIA events. Keep the original event log intact.
- Record the application version/commit, Python virtualenv package versions, NVIDIA driver version, and whether the crash occurs with Story-Dubber closed. This helps separate app load from system-wide driver stability.
- Use Windows Reliability Monitor for the timestamp and crash summary. Do not change BIOS, drivers, security settings, or enable Driver Verifier automatically as part of this application audit.

## Current application evidence

- The backend reported the RTX 2050 through PyTorch CUDA in `backend/.venv`.
- A five-panel pipeline sampled 8.79 GiB peak whole-system RAM use, 7.03 GiB minimum available RAM, 1.26 GiB peak GPU memory use, and 31.0% maximum sampled CPU.
- 15/30/60-panel draft renderer checks remained sequential and sampled at least 7.38 GiB available RAM.

These measurements characterize only the tested application workloads at the time of the run. They are not a diagnosis of the prior bugcheck.
