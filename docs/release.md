# Svinka 1.0.0 release candidate

The candidate is a private review build. Assembly uses read-only GitHub permissions. It never creates a tag, publishes a release, deploys the backend or flashes a board.

## Build

1. Merge the reviewed changes. Record the full commit on main. Wait for the seven push workflows on that commit to succeed. PR checks use a different commit.
2. On GitHub choose **Actions → Assemble Svinka release candidate → Run workflow → main**. Download the resulting artifact. If CI failed, is missing or the desktop artifacts expired, resolve that first. A new reviewed main push produces a fresh set of artifacts.
3. Alternatively, from a checkout of that commit on Windows with Python 3.12 and an authenticated [GitHub CLI](https://cli.github.com/manual/gh_run_download), run the commands below. The output directory must be new.

```powershell
$commit = git rev-parse HEAD
python deploy/candidate.py $commit
Set-Location dist/Svinka-1.0.0-rc.1
Get-Content build.json
Get-Content SHA256SUMS.txt
Get-FileHash -Algorithm SHA256 SvinkaCompanion-Setup.exe
Get-FileHash -Algorithm SHA256 SvinkaCompanion-linux-x86_64.tar.gz
```

Verify the recorded commit, desktop build run, expected filenames and hashes. Confirm the download came from your repository. Checksums detect changes but cannot establish publisher identity. Treat these packages as unsigned. Keep Windows security protections enabled. Firmware is built from the matching source with the board settings in the firmware workflow. Companion does not flash firmware.

## Physical acceptance record

Copy the table to a private checklist per candidate. Record date, commit, firmware, test OS and observations. Leave untested items pending. Keep credentials, setup codes, private photos and location information out of the record.

| Check | Expected result | Result |
| --- | --- | --- |
| Enclosure, USB and startup | No strained cables or pressure on the touch panel. Powered from her normal PC port, boots and stays stable. | Pending |
| Install on clean Windows account | Installer launches. Pairing succeeds with a fresh code and refuses reuse. | Pending |
| Cross-network send | Using [hosting guide](hosting.md), publish by cellular while her PC uses home internet. Correct screen and message appear. | Pending |
| Physical touch and animation | A tap reacts and returns to the design. Heart, ears, text edges and artwork look correct. | Pending |
| Consent | Check default sharing settings. Enable with permission, verify reports, disable and repeat. | Pending |
| Offline recovery | Disconnect internet and USB separately. After reconnect, latest revision wins without repeat sends. | Pending |
| Restart | Test login startup, sleep/wake, pause, resume and clean exit. Confirm the port is released. | Pending |
| Data recovery | Restore an encrypted off-host backup on a disposable system. Check catalog, active design and pending schedules. | Pending |
| Upgrade and uninstall | Verify retained settings on upgrade and startup removal after uninstall. | Pending |

Block final release on any outstanding regression. For a final build, update the installer and candidate version consistently, rerun CI, verify the new hashes and acceptance record, then have the maintainer review release notes and explicitly publish. Include supported firmware, migration steps, known limitations and rollback instructions. Keep the previous installer and compatible server snapshot.
