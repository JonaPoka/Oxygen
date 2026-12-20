<p align="center">
  <img src="branding/icons/ring/oxygen_ring_256.png" width="112" alt="Oxygen logo">
</p>

<h1 align="center">Oxygen</h1>

<p align="center">
  A private, independent web browser built on Chromium.
</p>

<p align="center">
  <a href="https://github.com/JonaPoka/Oxygen/actions/workflows/build-windows.yml"><img src="https://github.com/JonaPoka/Oxygen/actions/workflows/build-windows.yml/badge.svg" alt="Windows build status"></a>
</p>

Oxygen is a desktop browser for people who want the speed and compatibility of
Chromium without the data collection. It builds on
[ungoogled-chromium](https://github.com/ungoogled-software/ungoogled-chromium),
which removes Chromium's dependency on Google services, and adds its own
interface and privacy controls.

## Principles

- **Private by default.** No telemetry, no account requirement and no
  background connections to Google.
- **Compatible.** Oxygen uses the same engine as Chrome and Edge, so modern
  websites work as intended.
- **Focused.** The interface stays out of the way and leaves the attention on
  the page.
- **Transparent.** Every change Oxygen makes to Chromium is published in this
  repository as a patch that anyone can review.

## Project status

Oxygen is in **alpha** and supports 64-bit Windows 10 and 11. It is not yet
recommended as a primary browser.

Ad blocking (including ads in YouTube videos), tracker blocking and
tracking-link removal are built in and on by default. Fingerprinting protection, which includes giving a site a new identity,
is optional, off by default and still experimental: commercial fingerprinting
services can recognize the browser despite it.

[Atoms](docs/atoms.md) add features to the browser itself. Oxygen comes with Atoms
that reject cookie banners, save memory, sort downloads, automate the browser,
download YouTube videos and change its colors. You can write and install your own;
each one is signed, allowed by you and checked on every start.

## Download

There is no public release yet. Installers and portable builds will be
published on the [Releases](https://github.com/JonaPoka/Oxygen/releases) page.

## Security

Oxygen follows the Chromium version supported by ungoogled-chromium. Two
differences from Chrome are important to know about:

- **Updates are manual.** Oxygen does not update itself, so new versions have
  to be installed as they are released.
- **Google Safe Browsing is not included.** Oxygen does not warn about known
  phishing or malware sites.

## Documentation

- [Building Oxygen](docs/building.md): requirements, build steps and packaging
- [Oxygen Atoms](docs/atoms.md): using, writing and signing Atoms
- [Patch series](patches/README.md): how Oxygen's changes to Chromium are organized

## Contributing

Bug reports and suggestions are welcome in the
[issue tracker](https://github.com/JonaPoka/Oxygen/issues). For larger changes,
please open an issue first so the approach can be discussed.

## Acknowledgements

Oxygen is made possible by [Chromium](https://www.chromium.org/Home/),
[ungoogled-chromium](https://github.com/ungoogled-software/ungoogled-chromium)
and [ungoogled-chromium-windows](https://github.com/ungoogled-software/ungoogled-chromium-windows).
It is an independent project and is not affiliated with or endorsed by Google
or the ungoogled-chromium authors.

## License

Oxygen is available under the [BSD 3-Clause License](LICENSE). Code from
Chromium and ungoogled-chromium remains under its original license.
