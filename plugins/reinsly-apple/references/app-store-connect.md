# App Store Connect

Use the [Apple reader](../app_store_connect.py) from a reviewed Reinsly Apple package on macOS. It needs Python 3.11 or later and the system `/usr/bin/openssl`. Live reads trust the macOS roots in `/etc/ssl/cert.pem` and ignore environment overrides for certificate files and directories. No Core installation or app-specific script is required.

## Configure a team key

Use a [team key](https://developer.apple.com/documentation/appstoreconnectapi/creating-api-keys-for-app-store-connect-api) with the least privilege needed. Keep the downloaded key in the signed-in user's home directory. Apple’s `altool` also searches this location. Store the key once and keep team metadata separate.

| Private location | Contents | Mode |
| --- | --- | --- |
| `~/.appstoreconnect/` and `private_keys/` inside it | Owned directories | `700` |
| `~/.appstoreconnect/private_keys/AuthKey_<KEY_ID>.p8` | Original private key with its Apple filename | `600` |
| `~/.appstoreconnect/reinsly.json` | Team issuer UUID and key ID only | `600` |

Example metadata with fictional IDs

```json
{
  "ASC_ISSUER_ID": "00000000-0000-0000-0000-000000000001",
  "ASC_KEY_ID": "EXAMPLE123"
}
```

Keep these files out of repositories, logs, prompts and shared folders. Do not paste the key into JSON or shell commands. The helper rejects symlinks, shared files and extended ACLs on the listed paths, including inherited ACLs. It uses the account home and ignores environment and project credential overrides. For a rotation, update the ID and key together, check existing consumers, and verify the replacement before retiring the old key.

## Check and read

Run from the Apple package directory, or use the absolute path to the reviewed helper. Use isolated Python. The local check only loads the key and checks its format.

```sh
python3 -IB app_store_connect.py check
```

For an authorized live read, replace the example with the app's exact bundle ID and choose one command.

```sh
python3 -IB app_store_connect.py versions com.example.product
python3 -IB app_store_connect.py builds com.example.product
python3 -IB app_store_connect.py runs com.example.product
```

- `versions` shows Apple platform, version and state. Confirm public availability separately.
- `builds` shows unexpired builds with their marketing version, build number, processing state and audience. Partial version or build inventories stop the command.
- `runs` shows up to 50 recent Xcode Cloud runs by descending number. Apple can omit the total when it supplies a page limit and self link. `more` reports whether Apple returned a next link or cursor. A false value alone cannot establish complete run history.

App lookup, versions and builds require an explicit total and a complete inventory. For every list, any supplied total must agree with the rows and pagination signals. Each GET uses a fresh [scoped team token](https://developer.apple.com/documentation/appstoreconnectapi/generating-tokens-for-api-requests). Keep the results private. The reader never starts a build or distributes an app. Follow the project's own checks for signing, release authorization, artifact inspection and promotion. Existing local tools with explicit key paths must point to the same private key after a move.
