# Environment agents and machine binding

Use separate pages below for cloud Satellite configuration, machine binding, local services, and installation.
For cloud operations, read [Scope](../common/scope.md) and [Preflight checks](../checks.md) first.
Local satellited actions check the client without cloud defaults; only install/bind run cloud checks.
See [Networks](../common/network.md) for three controls. Collect real-machine execution evidence separately.
Official guide: <https://help.aliyun.com/zh/starops/user-guide/environmental-agent.md>.

Read cloud for cloud configuration, client for local services, and installation for installation/binding.

| Task | Read directly |
| --- | --- |
| Cloud agents | [Cloud agents](satellites/cloud.md) |
| Machine inventory and unbinding | [Machines](satellites/machines.md) |
| Local client and services | [Client](satellites/client.md) |
| Installation and binding | [Installation](satellites/installation.md) |

## Command entry points

Original section links remain as entry points; detailed instructions are in the corresponding pages.

## get-satellite

See [get-satellite](satellites/cloud.md#get-satellite).

## list-satellites

See [list-satellites](satellites/cloud.md#list-satellites).

## create-satellite

See [create-satellite](satellites/cloud.md#create-satellite).

## update-satellite

See [update-satellite](satellites/cloud.md#update-satellite).

## delete-satellite

See [delete-satellite](satellites/cloud.md#delete-satellite).

## list-satellite-machines

See [list-satellite-machines](satellites/machines.md#list-satellite-machines).

## unbind-satellite-machine

See [unbind-satellite-machine](satellites/machines.md#unbind-satellite-machine).

## satellited check

See [satellited check](satellites/client.md#satellited-check).

## satellited status

See [satellited status](satellites/client.md#satellited-status).

## satellited start

See [satellited start](satellites/client.md#satellited-start).

## satellited stop

See [satellited stop](satellites/client.md#satellited-stop).

## satellited restart

See [satellited restart](satellites/client.md#satellited-restart).

## satellited install

See [satellited install](satellites/installation.md#satellited-install).

## satellited bind

See [satellited bind](satellites/installation.md#satellited-bind).

## Installation modes and data directories

See [Installation modes and data directories](satellites/installation.md#installation-modes-and-data-directories).

## Machine prerequisites

See [Machine prerequisites](satellites/installation.md#machine-prerequisites).
