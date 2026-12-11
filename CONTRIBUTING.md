# Contributing

## Before opening an issue

Search the existing issues for the affected project. Check its documented Minecraft versions, loaders and dependencies. If possible, reproduce the problem on a clean instance with only the required dependencies installed.

Include the exact project version, Minecraft version, loader and loader version, Java version, relevant configuration and reproduction steps. For library issues, identify the consuming mod and the affected API. Remove credentials and personal data from logs and configuration excerpts.

## Preparing a change

- Read the repository's README and development instructions. Use its documented branch, Gradle wrapper and supported Java toolchain.
- Keep changes focused and preserve compatibility with the versions and loaders the project declares as supported. Use version-specific overrides when necessary rather than introducing incompatible references into shared code.
- Document configuration changes, migration behavior and public API changes. Avoid unrelated formatting changes and generated build output.
- Run the relevant checks or builds documented by the project when possible. State which environments were verified and disclose checks that were not run.
- Open a pull request with a description of the behavior change, related issues and compatibility considerations. Use `Fixes #123` only when the pull request fully resolves that issue.

## Releases and licensing

Release publication and distribution credentials are managed by project maintainers. Do not include tokens, signing keys or local credentials in contributions. The license and contribution terms of each project are defined by that project's own repository; this file does not grant a license to its source code.
