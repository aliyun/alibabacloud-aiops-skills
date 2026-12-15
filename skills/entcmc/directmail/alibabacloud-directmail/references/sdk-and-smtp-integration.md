# DirectMail Application Integration Guide (V2 SDK & SMTP)

Use this guide when a developer asks an AI coding agent to integrate Alibaba Cloud DirectMail into an application (Python, Node.js/TypeScript, Java) or configure SMTP sending.

> **Reference-Only Requests**: When the user asks for SDK or SMTP integration reference code and documentation only, deliver concise single-snippet examples and key configuration guidance directly without scaffolding multi-file project trees, writing unit test suites, or running `pip install`, `npm install`, `mvn`, or live send tests unless the user explicitly asks for them.

---

## 1. Core Engineering Rules for Generated Code

1. **Always use Alibaba Cloud V2 SDKs (`dm20151123`)** — never generate legacy V1 `aliyun-python-sdk-dm` / `aliyun-java-sdk-dm` code unless explicitly requested for legacy maintenance.
2. **Never hardcode AccessKey ID/Secret or SMTP passwords in source code**:
   - For OpenAPI SDKs, use the **Alibaba Cloud Credentials default chain** (`ECS RAM Role` / `OIDC` / `CLI profile` / `ALIBABA_CLOUD_ACCESS_KEY_ID` & `ALIBABA_CLOUD_ACCESS_KEY_SECRET` environment variables).
   - For SMTP, load `DM_SMTP_USER` and `DM_SMTP_PASSWORD` from environment variables or KMS Secrets Manager.
3. **Match Endpoint to Region**:
   - `cn-hangzhou` → `dm.aliyuncs.com` (VPC: `dm-vpc.cn-hangzhou.aliyuncs.com`)
   - `ap-southeast-1` → `dm.ap-southeast-1.aliyuncs.com`
   - `us-east-1` → `dm.us-east-1.aliyuncs.com`
   - `eu-central-1` → `dm.eu-central-1.aliyuncs.com`
4. **Always pass `address_type = 1`** for configured sender addresses, and set `reply_to_address = True` only when the sender address has a verified reply-to address.
5. **Do not retry blindly on permanent 4xx errors** (`InvalidMailAddress.*`, `InvalidToAddress.*`, `InvalidQuota`). Log `request_id` and `env_id` for delivery diagnostics via `SenderStatisticsDetailByParam`.

---

## 2. Python V2 SDK (`alibabacloud_dm20151123`)

```bash
pip install 'alibabacloud-dm20151123==1.11.2' 'alibabacloud-credentials==1.0.13'
```

```python
import os
from alibabacloud_credentials.client import Client as CredClient
from alibabacloud_dm20151123.client import Client as DmClient
from alibabacloud_dm20151123 import models as dm_models
from alibabacloud_tea_openapi import models as open_api_models
from alibabacloud_tea_util import models as util_models


def create_dm_client(endpoint: str = "dm.aliyuncs.com") -> DmClient:
    # Uses default credential chain (ECS RAM Role, OIDC, env vars, ~/.aliyun/config.json)
    credential = CredClient()
    config = open_api_models.Config(credential=credential, endpoint=endpoint)
    return DmClient(config)


def send_single_email(to_address: str, subject: str, html_body: str) -> str:
    client = create_dm_client(os.environ.get("DM_ENDPOINT", "dm.aliyuncs.com"))
    request = dm_models.SingleSendMailRequest(
        account_name=os.environ["DM_SENDER_ADDRESS"],  # e.g. notice@mail.example.com (Sendtype=trigger)
        address_type=1,
        reply_to_address=False,
        to_address=to_address,
        subject=subject,
        html_body=html_body,
        tag_name=os.environ.get("DM_TAG_NAME", "transactional"),
        click_trace="0",
    )
    runtime = util_models.RuntimeOptions(connect_timeout=10000, read_timeout=30000)
    response = client.single_send_mail_with_options(request, runtime)
    return response.body.env_id
```

---

## 3. Node.js / TypeScript V2 SDK (`@alicloud/dm20151123`)

```bash
npm install --save-exact @alicloud/dm20151123@1.11.1 @alicloud/openapi-client@0.4.15 @alicloud/credentials@2.4.8 @alicloud/tea-util@1.4.11
```

```typescript
import Dm20151123, { SingleSendMailRequest } from '@alicloud/dm20151123';
import * as OpenApi from '@alicloud/openapi-client';
import Credential from '@alicloud/credentials';
import * as Util from '@alicloud/tea-util';

export function createDmClient(endpoint = process.env.DM_ENDPOINT ?? 'dm.aliyuncs.com'): Dm20151123 {
  const credential = new Credential();
  const config = new OpenApi.Config({ credential, endpoint });
  return new Dm20151123(config);
}

export async function sendSingleEmail(toAddress: string, subject: string, htmlBody: string): Promise<string | undefined> {
  const client = createDmClient();
  const request = new SingleSendMailRequest({
    accountName: process.env.DM_SENDER_ADDRESS!, // Sendtype=trigger
    addressType: 1,
    replyToAddress: false,
    toAddress,
    subject,
    htmlBody,
    tagName: process.env.DM_TAG_NAME ?? 'transactional',
    clickTrace: '0',
  });
  const runtime = new Util.RuntimeOptions({ connectTimeout: 10000, readTimeout: 30000 });
  const response = await client.singleSendMailWithOptions(request, runtime);
  return response.body?.envId;
}
```

---

## 4. Java V2 SDK (`com.aliyun:dm20151123`)

Maven dependency:

```xml
<dependency>
    <groupId>com.aliyun</groupId>
    <artifactId>dm20151123</artifactId>
    <version>2.0.0</version> <!-- Pin latest 2.x release from Maven Central -->
</dependency>
<dependency>
    <groupId>com.aliyun</groupId>
    <artifactId>credentials-java</artifactId>
    <version>0.3.11</version>
</dependency>
```

```java
import com.aliyun.credentials.Client;
import com.aliyun.dm20151123.models.SingleSendMailRequest;
import com.aliyun.dm20151123.models.SingleSendMailResponse;
import com.aliyun.teaopenapi.models.Config;
import com.aliyun.teautil.models.RuntimeOptions;

public final class DirectMailSender {
    private final com.aliyun.dm20151123.Client dmClient;

    public DirectMailSender(String endpoint) throws Exception {
        Client credentialClient = new Client(); // Default credential chain (RAM Role / env vars)
        Config config = new Config()
                .setCredential(credentialClient)
                .setEndpoint(endpoint); // e.g., "dm.aliyuncs.com"
        this.dmClient = new com.aliyun.dm20151123.Client(config);
    }

    public String sendSingle(String accountName, String toAddress, String subject, String htmlBody) throws Exception {
        SingleSendMailRequest request = new SingleSendMailRequest()
                .setAccountName(accountName)
                .setAddressType(1)
                .setReplyToAddress(false)
                .setToAddress(toAddress)
                .setSubject(subject)
                .setHtmlBody(htmlBody)
                .setClickTrace("0");
        RuntimeOptions runtime = new RuntimeOptions()
                .setConnectTimeout(10000)
                .setReadTimeout(30000);
        SingleSendMailResponse response = dmClient.singleSendMailWithOptions(request, runtime);
        return response.getBody().getEnvId();
    }
}
```

---

## 5. SMTP Integration (When OpenAPI SDK Is Not Used)

SMTP is useful for frameworks/off-the-shelf tools (Spring Mail, Nodemailer, Django, Grafana, GitLab) that speak standard SMTP.

| Setting | Value |
| :--- | :--- |
| **Host (`cn-hangzhou`)** | `smtpdm.aliyun.com` |
| **Host (`ap-southeast-1`)** | `smtpdm-ap-southeast-1.aliyuncs.com` |
| **Host (`us-east-1`)** | `smtpdm-us-east-1.aliyuncs.com` |
| **Host (`eu-central-1`)** | `smtpdm-eu-central-1.aliyuncs.com` |
| **Recommended Port** | **`465`** (Implicit SSL/TLS — works on Alibaba Cloud ECS) |
| **Fallback Port** | **`80`** (Plain or explicit `STARTTLS` — works on Alibaba Cloud ECS; avoid port `25` on ECS because ECS blocks outbound `25` by default) |
| **Username** | Full sender address (e.g., `notice@mail.example.com`) |
| **Password** | SMTP password set on the sender address in DirectMail Console (NOT your Alibaba Cloud login password or AccessKey Secret) |

### Python `smtplib` (SSL Port 465) Example

```python
import os
import smtplib
from email.message import EmailMessage

msg = EmailMessage()
msg["From"] = os.environ["DM_SMTP_USER"]
msg["To"] = "recipient@example.com"
msg["Subject"] = "Verification Code"
msg.set_content("Your verification code is valid for 5 minutes.")

host = os.environ.get("DM_SMTP_HOST", "smtpdm.aliyun.com")
with smtplib.SMTP_SSL(host, 465, timeout=15) as server:
    server.login(os.environ["DM_SMTP_USER"], os.environ["DM_SMTP_PASSWORD"])
    server.send_message(msg)
```
