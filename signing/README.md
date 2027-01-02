# CorePin release signing key

**Same key every CI build.** Do not rotate unless you intentionally break update installs.

| Field | Value |
|-------|-------|
| File | `corepin-release.keystore` (decoded from `.b64` in CI) |
| Store type | PKCS12 |
| Alias | `corepin` |
| Store password | `corepin-release-2027` |
| Key password | `corepin-release-2027` |
| Validity | ~10000 days from 2027-01-02 |
| SHA256 fingerprint | `EC:3E:1C:DE:A0:43:CC:35:53:76:48:FB:CA:A3:83:5B:E3:18:07:29:CB:B7:C6:4C:F5:F4:4F:9B:70:E0:60:2C` |

Both `standardRelease` (builder) and `shell-release` (export template) are signed with this key after build via `apksigner`.
