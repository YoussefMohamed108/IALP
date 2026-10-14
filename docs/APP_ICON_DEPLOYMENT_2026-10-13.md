# Icon-enabled executable website release

## Deploy result

- URL: https://ialpgrad.vercel.app/
- Download: https://ialpgrad.vercel.app/downloads/IALP.exe
- Target: production.
- Status: READY, promoted after staged-download verification.
- Source: local allowlisted static bundle; repository base
  `f5b59fd9f9a524afc73cddf109bec0ba1807551b` plus uncommitted workspace changes.
  This is not a Git-linked deployment or a claim that changes were pushed.
- Framework: static HTML/CSS/JavaScript, Vercel Other preset.
- Build duration: 3.920 seconds from platform buildingAt to ready timestamp;
  excludes the executable upload and promotion.
- Deployment: `dpl_5Aju76Mo5exEpdkcQFbEkMY8srzq`.
- Immutable deployment URL:
  https://ialp-klpynvg9l-youssefmohamed108s-projects.vercel.app

## Verification evidence

- Fresh guide/icon tests: 5 passed. The first attempt failed to create pytest's
  sandbox default temporary directory; rerunning with a new workspace-local
  temporary directory passed without application-code changes.
- Six uploaded files only: index.html, release-notes.md, vercel.json,
  static/project-guide.css, static/project-guide.js, downloads/IALP.exe.
- No backend proxy rewrites, repository upload, secrets, credential files,
  model weights or paid services were added.
- Local, staged authenticated download and public unauthenticated download
  have the same SHA-256:
  `69AE3B8D674BEFC687B5B82BB312E485B3A3876D003550A94CB954B115841BA4`.
- Executable length: 78,435,710 bytes. Existing unsigned testing limitations
  remain; no models were newly trained or bundled in this update.
- Public guide and release notes returned HTTP 200. The guide includes the
  download link and hardware calculator; release notes include the new hash.
- Verified alias `ialpgrad.vercel.app` belongs to the intended IALP project
  `prj_WRgTktdavjR2WalEIlewX24NXANc` in team
  `team_0JDFBbMA8A0s12Et63feEX0V` and points to this deployment.

## Domain discrepancy

The earlier address `ialp-seven.vercel.app` returned 404. Live project-domain
and alias inspection showed the currently configured public domain is
`ialpgrad.vercel.app` (created before this release). It was automatically
assigned by promotion. This release did not rename the domain or restore the
old alias. Earlier documentation mentioning ialp-seven is historical.

## Post-deploy observability

- Error scan: no error/fatal runtime-log groups returned for this deployment
  in the 30-minute production window. This is a static site with no inference
  functions; absence of runtime logs does not prove absence of all CDN errors.
- Drains: unverified; the scoped Drains API returned 404, not a confirmed empty
  list.
- Monitoring: continuous external monitoring was not verified or configured.

The public guide and download remain independent of the project owner's PC.
All previous academic-cutover and specialist-runtime limitations still apply.
