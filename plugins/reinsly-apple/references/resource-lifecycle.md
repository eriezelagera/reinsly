# Apple resource lifecycle

Use the project's approved runner. The optional [adapter](../resources.py) owns no tools or permissions. Without a runner report execution and cleanup as unverified. Keep the same protection when Core is absent. The runner supplies durable reserve, bind and finalization operations equivalent to Core.

## Before allocating

Verify the active workspace, developer environment, simulator set, runtime, approved provider and exact destination. Prefer an isolated set. Confirm session defaults and operation-specific support in this workspace, including targeted teardown and fresh inventory. Stop before creating anything if a required operation is unavailable. Any native fallback needs separate project approval and fixed arguments. Exclude physical devices and shared runtimes.

Construct `Session(run, provider, target, destination)`. Pass the five verified target strings in the order above, with destination supplied separately as an exact UDID. The trusted provider normalizes fresh, complete observations to schema 1. These are adapter contracts, independent of vendor operation names.

| Inventory field | Required observation |
|---|---|
| `target`, `revision` | Exact target tuple and strictly increasing observation number |
| `operations` | Set including `inventory`, `session_show_defaults` and each requested action. Creation and cloning also require `creation_identity`. |
| `devices` | Simulator UDID to tuple of immutable instance ID, runtime, booted flag and active-consumer flag |
| `pairs`, `defaults` | Pair ID to tuple of endpoints, current defaults including destination |

The runner must support `check_release(lease)` to revalidate policy and run records before each teardown write, including deletion after shutdown. The provider must also reject stale writes and atomically verify the target, authorization, identity and activity against the supplied revision. An unavailable or partial inventory must raise.

## During and after use

- Use `create(source=None)` for disposable destinations. A clone needs an approved baseline source. The provider's `create(revision, source)` must return the exact `(UDID, immutable_instance_id)` tuple from the creation operation. Both must be new and match the next inventory in the approved target. A missing or conflicting receipt leaves an unresolved reservation. Never infer ownership from a later inventory, a name or a test framework clone.
- Use `pair(left, right)` only for two owned, inactive endpoints. Use `select(key)` for temporary destination changes. Preserve concurrent changes. Never unpair, reset, erase, delete or shut down borrowed devices.
- Reserve tests, recordings and processes with `dependency(key)` and any pair and selection leases they consume. Collect results and stop exact owned producers before releasing dependencies. Use a bounded wait. Keep any uncertain resources open for reconciliation.
- In the runner's guaranteed exit path restore changed defaults, unpair owned inactive endpoints, shut down disposable simulators and verify exact absence in a fresh inventory. Reconcile the original inventory, prior settings, concurrent activity and protected outputs independently before claiming success.
- Keep signed archives, symbols, submission products, export receipts and requested evidence in approved custody from creation. Separate temporary exports, build trees, recordings and new result bundles. Resolve project retention before disposing of any of them. Never clear shared DerivedData, caches, Xcode logs, runtimes or existing bundles.
