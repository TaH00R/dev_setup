# Dev Setup for Arch Linux

The `dev-setup-bin` recipe downloads the x86_64 Linux release from GitHub.
It installs the bundled application under `/usr/lib/dev-setup` and links
`/usr/bin/dev-setup` to the launcher. Python is included.

## Build and install

Review `PKGBUILD` first. Run these commands as a regular user from this directory
with the Arch `base-devel` group installed.

```sh
makepkg -si
dev-setup --version
dev-setup
```

To remove the package, run `sudo pacman -R dev-setup-bin`. Removing the package
leaves personal settings and separately installed developer tools in place.

## Prepare a release

1. Set the application version in `app/__init__.py`. Build the Linux bundle
   with the native GitHub workflow and download its archive and JSON sidecar.
2. Run `packaging/aur/prepare.sh /path/to/DevSetup-VERSION-linux-x86_64.tar.gz`
   from the repository root on Arch with `jq` installed. The script checks the
   version, platform, architecture and SHA-256. Use the same archive for GitHub.
3. Copy the archive and recipe to a temporary directory and run `makepkg`.
   Check installation, upgrade and removal on a disposable Arch system.
4. Commit `PKGBUILD` and `.SRCINFO` before tagging. For a packaging-only change,
   increment `pkgrel` and regenerate `.SRCINFO` with `makepkg --printsrcinfo`.
5. Publish the GitHub assets. Run `packaging/aur/publish.sh vVERSION` with an
   AUR-authorized SSH key. It checks the public download against the recipe,
   clones the AUR Git repository and commits only the two packaging files.

## Optional automatic publishing

The GitHub workflow is off by default. To enable it, configure the `aur`
environment with a dedicated AUR deploy identity in `AUR_SSH_PRIVATE_KEY`
and set the repository variable `AUR_PUBLISH` to `true`. Limit environment
access to trusted release tags and require review. Keep personal keys local.
Stable releases published on GitHub then trigger the same publication script.
The pinned AUR host key can be checked against https://aur.archlinux.org/.
