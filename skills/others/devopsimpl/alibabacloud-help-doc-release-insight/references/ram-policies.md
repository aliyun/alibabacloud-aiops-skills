# RAM Permission List

This skill **requires no RAM permissions** (required_permissions is empty).

Reason: the skill only accesses the following public, read-only, authentication-free
page-data endpoints. It calls no Alibaba Cloud OpenAPI, reads or writes no cloud
resources, and needs no AccessKey or login session:

- `yunzhi.aliyun.com/api/feature/*` — public product-release list/type endpoints
  (non-official open API)
- `help.aliyun.com/zh/llms.txt` and `.md` direct rendering — official AI-agent
  document interfaces
- `help.aliyun.com/help/json/menupath.json` / `getDocExtra.json` — public help-center
  catalog and metadata endpoints

Network access follows least privilege: only the public domains above.
`--notify-webhook` sends the digest to a URL only when the user explicitly supplies it
(DingTalk robot webhook compatible); no local user data is ever sent.