# Allow access to an application port

Check the Linux host firewall and ECS security group against the application's actual listening port and authorized source. Verify access from the client.

## Procedure

1. **Identify the access path.** On the instance, check the listening address, protocol and port, and verify the service locally. Determine whether the client connects over the public network, private network or an existing management channel. Record its actual source IP or CIDR, the relevant host rules and attached security groups. Identify other instances affected by a shared group.
2. **Add missing rules.** Inspect the effective host firewall and inbound security group rules. If they already allow the requested access, go straight to verification. Otherwise use the existing management tool to allow only the approved source, protocol and port. Preserve SSH access and other existing rules. Confirm the affected instances and authorization before changing a shared group. If a broader rule already allows access, explain the existing exposure. Adding a narrower rule will not restrict it. [Manage the Linux firewall](https://help.aliyun.com/zh/ecs/user-guide/enable-or-disable-the-system-firewall-in-a-linux-instance) · [Check security group rules](https://help.aliyun.com/zh/ecs/user-guide/safety-set-of-rules-to-detect)
3. **Verify and record the change.** Access the actual endpoint from the agreed source. Check rule persistence if required and verify the original management connection. If access fails, check the listener, routing and filtering rules. To roll back, remove only rules added during this operation or restore entries it changed, then retest the original access.
