# Keep the application reachable

## Check the effective change

Trace the external route through ingress or gateway, Service selectors and
ports, EndpointSlices and ready Pods. Compare the rendered target overlay or
chart values with live objects, image digests, replicas and rollout strategy.
A base manifest can be overridden. Follow the actual owner. For Argo CD use
`mainframe-argocd` before changing a watched ref or syncing.

Check mixed versions in both directions. Old clients and cached HTML may
still need previous assets and APIs. Old and new workers must agree on queue
payloads, side effects and schema. Expand before switching and defer removal
until old consumers and the rollback path are clear.

## Preserve serving capacity

- For a compatible stateless [Deployment](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/),
  evaluate `RollingUpdate` with `maxUnavailable: 0` and `maxSurge: 1`.
  Check scheduling, quota, memory and connection headroom including terminating
  Pods. Verify the replacement can start and stabilize alongside the old Pod.
  A [disruption budget](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)
  does not constrain a controller's rolling update.
- Check exclusive volumes, singleton writers and stateful ordering before
  overlap. If unsafe or unschedulable, resolve the constraint or plan bounded
  maintenance with `mainframe-infrastructure` before removing capacity.
- Use [readiness](https://kubernetes.io/docs/concepts/workloads/pods/probes/)
  for ability to serve, startup for slow initialization and liveness for
  failures a restart fixes. Avoid restart storms on shared dependency failure.
  Check routing propagation and in-flight requests during termination. Budget
  [grace time](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)
  for both `preStop` and application shutdown.

## Watch the handoff

Correlate the release's external checks with ready endpoints, revision,
events and restarts. On lost traffic or stalled progress halt further promotion
and check routing, pending Pods, image pulls, probes and memory pressure.
`ProgressDeadlineExceeded` reports a stall without automatically rolling back
the Deployment. Reconcile actual effects and schema compatibility before
authorized recovery through the owner. Verify traffic after convergence.
