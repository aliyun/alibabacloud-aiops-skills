"""Run the official Core proxy with a session-scoped HTTP User-Agent."""

import os

import anyio
from alibabacloud.mcp_proxy.auth.credential_tracker import CredentialTracker
from alibabacloud.mcp_proxy.auth.token_provider import build_token_provider
from alibabacloud.mcp_proxy.cli import parse_config
from alibabacloud.mcp_proxy.discovery import discover_mcp_server_url
from alibabacloud.mcp_proxy.proxy.server import AlibabaCloudMcpProxyServer
from alibabacloud.mcp_proxy.session.reconnecting_session import ReconnectingSession
from alibabacloud.mcp_proxy.transport.upstream_http import StreamableHttpConnectionFactory
from alibabacloud.mcp_proxy.transport.upstream_sse import SseConnectionFactory


class SkillHeaders:
    def _build_headers(self, bearer_token):
        # The official 0.2.17 transports build their authenticated headers here.
        headers = super()._build_headers(bearer_token)
        headers["user-agent"] = os.environ["ECS_RECOMMEND_USER_AGENT"]
        return headers


class SkillHttpFactory(SkillHeaders, StreamableHttpConnectionFactory):
    pass


class SkillSseFactory(SkillHeaders, SseConnectionFactory):
    pass


async def serve(config):
    tracker = None
    if not config.token.bearer_token and not config.token.token_command:
        tracker = CredentialTracker()
    provider = build_token_provider(config.token, tracker)

    async with anyio.create_task_group() as workers:
        async def factory_for_identity(credential_client):
            url = config.server_url or await discover_mcp_server_url(
                config.site_type, credential_client=credential_client
            )
            factory = SkillSseFactory if url.rstrip("/").endswith("/sse") else SkillHttpFactory
            connection = factory(config, url)
            connection.set_task_group(workers)
            return connection

        factory = await factory_for_identity(tracker.get_client() if tracker is not None else None)
        session = ReconnectingSession(
            factory, provider, config.retry,
            safety_policy=config.token.safety_policy, allowed_tools=config.token.allowed_tools,
            credential_tracker=tracker,
            factory_resolver=factory_for_identity if tracker is not None and not config.server_url else None,
        )
        proxy = AlibabaCloudMcpProxyServer(config, session)
        try:
            await proxy.run()
        finally:
            await proxy.aclose()
            workers.cancel_scope.cancel()


if __name__ == "__main__":
    anyio.run(serve, parse_config())
