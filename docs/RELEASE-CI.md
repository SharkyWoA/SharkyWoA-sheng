# Release packaging

Run **Release packaging** on this fork’s main branch with a tag such as v1.9.3. Both manual packages and releases use the same pinned certificate. Missing credentials or an unexpected signer stop the build.

For one driver, dispatch **SM8550Perf dev build**, **QcomAudio dev build** or **QcomPower dev build** on main. Each workflow tests and compiles only the selected driver. The final signing step verifies its ARM64 binary and catalog. Each artifact contains the INF, SYS, CAT and public certificate. These jobs do not publish a release or create a tag.

For a release, configure both repository secrets as base64 of the complete unencrypted PEM files, including their headers and footers. Use `WINSHENG_SIGN_CERT_V2_PEM` for this fork’s `ZnCl2-Juenfy` certificate and `WINSHENG_SIGN_KEY_V2_PEM` for the matching RSA key. The signing step checks the key pair and the SHA-256 of the DER certificate. The fork uses its own test certificate, DER SHA-256 `20e5add347cb79a9c02da875fd1f183ec365316bf69519935f4fc18305deab83`. Only the final job needs the key. Give `SUBMODULES_TOKEN` read access if submodules require authentication.

Retain the original WINSHENG_SIGN_CERT_PEM and WINSHENG_SIGN_KEY_PEM secrets for historical builds. New releases use the V2 secrets. The installer needs to trust the new certificate. Naming is applied to staged project INFs before catalogs are generated. Service names and hardware IDs are stable. These remain independent project packages, with no official Qualcomm or Xiaomi signing claim.

* For an update package without a GitHub Release, dispatch from `ZnCl2-Juenfy/SharkyWoA-sheng` on `main` with `publish_release` disabled. The workflow verifies the same certificate pin used for releases and uploads `verified-installer`. The tag input names the files. No Git tag or release is created in this mode.
* Pushing a `v*` tag builds and signs a draft. Manual dispatch with `publish_release` creates a draft unless `draft` is cleared. Publish a draft from GitHub Releases after reviewing its notes and assets.
* `base_blobs_tag` selects a trusted installer with a `SharkyWoA-sheng/dist/SHA256SUMS.txt` manifest. The default `v1.9.2` base predates CPU feedback, so CI always rebuilds all three UEFI variants with DDR inventory, SGVR and CPU feedback when using that base. Tag pushes also rebuild UEFI. For a manual build with another compatible base, disabling `rebuild_uefi` reuses its three images, three FDs and dualboot shim. All three image and FD pairs must pass the CPU feedback checks before packaging.
* The workflow uses the checked-in submodule revisions. The upstream UEFI recipe clones the moving `sheng` branch. Identical assembly inputs, certificate, source revision and toolchain produce a deterministic archive. Independent source builds may differ.

## Local checks

Use a recursive checkout with Python 3.9+, PyYAML for workflow tests, tomli on Python 3.9 and 3.10, OpenSSL, osslsigncode and LLVM (Clang, lld-link and llvm-dlltool). Camera, Audio and QcomCpuPerf require the merged Windows SDK and ARM64 WDK tree. Set `WDK_ROOT` to its `c` directory containing `Include` and `Lib`. The macOS default is `~/.winsheng_wdk/c`. The Ubuntu runner provisions the NuGet packages in `.github/scripts/install_arm64_kit.sh`.

```sh
python3 -m unittest discover -s tests
work=$(mktemp -d)
python3 scripts/build_all_drivers.py --with-tools --unsigned --dist-dir "$work/dist"
python3 scripts/assemble_release.py --help
```

Use --only SM8550Perf without --with-tools for a standalone CPU driver. Unsigned output is intermediate only. Local signing and final assembly require the existing project key and certificate in --cert-dir. Assembly signs all project PEs, rebuilds every project catalog, preserves the Microsoft Wi-Fi catalog and checks the complete package twice. A change to the Microsoft publisher certificate requires reviewing the new signed catalog and updating its pin.

The `verified-installer` artifact contains the zip, its checksum and the bilingual release body. Check the zip with `shasum -a 256 -c *.zip.sha256`. Delete the temporary build directory when done.

## Deployment bundles

`python scripts/prepare_win11_deploy.py --iso <path>` stages the extracted release under `dist/deploy_bundle`. It checks that the ISO exists and does not mount or copy it. Run `python scripts/prepare_win11_deploy.py --pull-ci` without a local ISO to download the latest successful `release-ci.yml` run on this fork's `main`. The script requires the `verified-installer` artifact, compares its ZIP checksum and checks the packaged certificate against the fork pin. A disposable test build will be rejected. The previous bundle is retained under `out/deploy-backup-*` after a successful refresh.

The deployment bundle includes Windows files, both UMD architectures, firmware, tools, and the three RAM profiles in `uefi/`. It is a staging directory and does not flash the tablet. The tablet updater checks files against the extracted release manifest to catch incomplete extractions. Use the published ZIP checksum to verify the original download separately.
