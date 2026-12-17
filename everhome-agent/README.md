# everhome-agent

The EverHome self-improvement agent (`ops/auto_update/agent.py` in
[rexbut/pipecat](https://github.com/rexbut/pipecat)). It runs next to pipecat, in its namespace:

- it reads the improvement requests the voice bot queued on pipecat's data volume;
- Claude Code writes each one on a branch `auto/<id>`, with file edits only;
- the agent checks the change (allowed files, size, forbidden calls, compile, bot import,
  tools, tests) and pushes the branch;
- a satellite announces it, and **only a request the user approved by voice** is merged,
  tagged and deployed (Argo CD `image.tag` of pipecat), with automatic rollback.

The image is `ghcr.io/rexbut/pipecat:agent-<version>`, built on the pipecat image of the same
version, so the checks run with the bot's own dependencies.

## Rights

- **Kubernetes:** `get`/`list` pods in its namespace, and `get`/`patch` the pipecat Argo CD
  Application, that one only.
- **GitHub:** a deploy key with write access, for this one repository.
- **Claude Code:** a token from `claude setup-token`.

## Secrets, created by hand in the release namespace

```sh
kubectl -n pipecat create secret generic everhome-agent-ssh --from-file=id_ed25519=<private key>
kubectl -n pipecat create secret generic everhome-agent-claude --from-literal=token=<token>
```

## Values

```yaml
nodeSelector:
  kubernetes.io/hostname: pi-kube02   # pipecat's node: its data volume is ReadWriteOnce
```
