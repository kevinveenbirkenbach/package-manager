# 004 - Base images are pinned by digest

## User Story

Somebody builds pkgmgr's container today and again next week, from the same
commit, and gets two different results, because the image it starts from has
moved in between. If that image were ever swapped for a bad one, the build would
take it without a word. From now on the source names the exact image by its
fingerprint, and a bot proposes each newer one as a pull request, so that every
change of the foundation is seen, tested and can be taken back.

As the maintainer of pkgmgr, I want every base image pinned by digest and
renewed by pull request, so that the same commit always builds on the same
foundation.

## Decisions (2026-12-22, confirmed with the approval of this file)

1. **The Dockerfile holds the pins**: one stage per distribution,
   *FROM \<image>:latest@sha256:\<digest> AS \<distribution>*. Dependabot reads
   and renews exactly this form. Rejected: digests in *scripts/build/base.sh*
   (Dependabot does not read shell files, so they would age unnoticed).
2. **No distribution is the default**: without the build argument the build
   ends in an empty stage and fails. Rejected: one distribution as default (its
   image would silently get the tag of another).
3. **One grouped pull request a day** for all distributions, merged only when
   the images of every distribution build and pass.
4. **Tests build on the pin, published images on the tag behind it**: on the
   day of a release and in the daily rebuild, the newest security updates must
   not wait for a pull request. Rejected: publishing on the pin as well
   (reproducible, but late by one merge, and the publish after a release could
   replace the image of the last night by one with older packages).
5. **An unpublished base stays testable**: *BASE_IMAGE=\<image>* replaces the
   pinned stage for one local build.

## Approach

```mermaid
flowchart TD
    subgraph A["📌 A · Pins"]
        A1["🧩 One pinned stage per distribution"]
        A1 --> A2["🧩 Build scripts pass the distribution"]
        A2 --> A3{"🧪 All five images build and pass in CI?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🤖 B · Renewal"]
        B1["🧩 Dependabot entry for docker"]
        B1 --> B2["👀 First pull request renews a digest"]
        B2 --> B3{"🧪 Green on every distribution?"}
        B3 -- "🔴 no: base image is broken, stay on the old pin" --> B2
    end
    B3 -- "🟢 yes" --> D1["🏁 Merge, release"]
```

## Acceptance Criteria

### Build

- [x] Every image the Dockerfile starts from is named with *@sha256:*
      (*test_every_distro_is_pinned_by_digest*).
- [x] *docker build .* without a distribution fails and tags nothing: the
      empty stage has no shell, so the build ends with *exec: "/bin/bash":
      stat /bin/bash: no such file or directory* and leaves no image.
- [x] A build with *BASE_IMAGE* set starts from exactly that image
      (*test_base_image_replaces_the_pinned_stage*; the build log names it in
      *[context \<distribution>] \<image>*).
- [x] A published image starts from the source that decision 4 names, and the
      log shows the digest it used. Releases before this change are rebuilt by
      their own scripts: on the same tag, without the digest in the log
      (*test_a_published_image_builds_on_the_newest_image_behind_the_pin*).

### Renewal

- [x] Dependabot opens one pull request for all distributions whose base
      changed.
- [x] The Scorecard finding on unpinned base images is closed by a scan, not
      dismissed.

### Tests

- Unit: the lookup of a distribution's pinned image, also for one the
  Dockerfile does not know.
- Integration: n/a: the scripts only call docker.
- E2E: the container builds of every distribution in CI.
