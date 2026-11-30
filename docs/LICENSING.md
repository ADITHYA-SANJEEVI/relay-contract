# Licensing status and third-party material

Relay-owned code and documentation are licensed under **Apache-2.0**, approved by
the repository owner on 2026-11-30. The canonical text is in [LICENSE](../LICENSE),
with Relay attribution in [NOTICE](../NOTICE). Python and frontend package
metadata declare the same SPDX identifier. Third-party material retains its own
licenses and notices; this grant does not relicense those components.

## Why Apache-2.0 was selected

Its explicit contributor patent grant and patent-litigation termination terms
are useful for an infrastructure project intended for outside contributions.
It also requires retaining license/notices and identifying modified files on
redistribution. [Apache-2.0 terms](https://www.apache.org/licenses/LICENSE-2.0).

MIT is a reasonable simpler alternative: a short permissive grant with copyright
and license notice retention, but no comparable express patent clause in its
text. Both allow commercial use and modification; neither requires downstream
publication of all Relay changes. [MIT terms](https://opensource.org/license/mit).
This comparison is an engineering assessment of those texts, not a completed
legal clearance of every transitive distribution.

## Observed dependencies and boundaries

The source-tree inspection found no vendored library source or bundled font
files. Dependencies are installed from `uv.lock` and `frontend/package-lock.json`.
This is not a forensic provenance guarantee. Do not relicense upstream material
under the Relay license.

- Installed Python metadata includes MIT, BSD, Apache-2.0, PSF-2.0 and dual-licensed
  packages, plus certifi (MPL-2.0) and psycopg/psycopg-binary (LGPL-3.0-only).
  Keep their notices and applicable source/relinking obligations when distributing
  environments or modified components. Their own license files remain authoritative.
- The npm lock lists primarily MIT/ISC/BSD/Apache packages, plus BlueOak-1.0.0,
  Python-2.0 and caniuse-lite's CC-BY-4.0 data. React/TanStack/router use MIT;
  Lucide includes ISC and MIT/Feather notices. Preserve dependency license and
  attribution files when distributing built frontend assets; a Relay license
  does not replace them. [Lucide license](https://github.com/lucide-icons/lucide/blob/main/LICENSE).
- `infra/minio/Dockerfile` downloads exact checksum-pinned upstream MinIO source
  commit `9e49d5e7a648f00e26f2246f4dc28e6b07f8c84a` and an exact MinIO Client
  binary release. Both are **AGPL-3.0** upstream programs, run as separate service
  tools, not copied into Relay Python source. The image retains the server license
  at `/licenses/minio-LICENSE`; the recipe records source/version identity.
  [Server license](https://github.com/minio/minio/blob/9e49d5e7a648f00e26f2246f4dc28e6b07f8c84a/LICENSE),
  [client license](https://github.com/minio/mc/blob/RELEASE.2025-08-13T08-35-41Z/LICENSE).
  The Relay Apache-2.0 license does not relicense either binary. Publishing
  prebuilt images or operating modified AGPL services needs a separate check of
  corresponding-source, notices and network-source obligations. This release
  publishes a source build recipe, not a container registry image.
- PostgreSQL and the container base layers retain their upstream licenses.
  Any future binary/image release must retain their applicable notices too.

No incompatible copied upstream source was identified in Relay-owned files during
this limited review. Neither MIT nor Apache-2.0 removes the independent obligations
above. Before a binary distribution, review the actual distributed contents,
include required notices/source offers and confirm any uncertain provenance.
