The GitHub Actions workflow downloads and runs the PPV EmbedIndia resolver assets
from rajhodedara/live-sport-plugin at commit
61d8207352a9ac1335e8f468c5760c198c766ac8. That repository declares the MIT
license. Assets are SHA-256 verified before execution. The local fetch shims in
this directory adapt the resolver to Node's built-in fetch without installing
the upstream project's full dependency tree.
