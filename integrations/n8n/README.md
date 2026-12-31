# n8n integration preview

Three inactive manual workflows demonstrate the AlumiCitadel local API. They require an n8n process in the **same host/network namespace** as the local Python server. The HTTP requests themselves are regression-tested. [Live n8n 3.7.9 Linux CI](https://github.com/alucinous/alumicitadel/actions/runs/53043645931) passed credential and workflow import, task submission, rejection before approval, independent approval, execution and listing in a disposable same-network-namespace setup. Operator installations, including separate Docker networks on Windows, remain unverified.

1. Start the demo host in a private terminal: `python -m alumicitadel.host --db citadel-demo.sqlite3`.
2. Import [submit-task.json](submit-task.json), [list-tasks.json](list-tasks.json) and [execute-approved-task.json](execute-approved-task.json) through n8n's JSON workflow import.
3. In each HTTP Request node, select an **HTTP Header Auth** credential with header name `Authorization` and value `Bearer <role-specific session>`. Set the submission credential to the lead session; execution requires the worker session. Use the appropriate own-role token for listing. Credentials and token values are intentionally absent from these files.
4. Manually run submission, review its ID, and sign in to the dashboard using the separate human reviewer session. Review the task and approve if appropriate.
5. In the execution workflow, replace the placeholder task ID with that approved ID. Run manually with the worker credential. Running before approval returns a generic permission denial.
6. Never send the human reviewer token into an agent workflow. Do not enable automatic retries on task execution. Sessions expire; rotate credentials when the host restarts.

The HTTP node uses loopback JSON requests, generic header authentication, redirects disabled, no automated approval, and no activation schedule. The examples disable execution-data retention where supported, but check your n8n instance settings and avoid real confidential data.

Docker-based n8n normally has a separate network namespace. Do **not** expose this experimental plaintext HTTP API on all interfaces or via a public tunnel. A trusted bridge or shared local network namespace requires a separate deployment design and is not currently provided.

Official references: [HTTP Request node](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.httprequest/) and [JSON workflow import](https://docs.n8n.io/workflows/export-import/).
