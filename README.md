<div align="center">

# UCP — Universal Commerce Protocol

**Một cổng chung để AI Agent mua sắm trên nhiều sàn, và người dùng luôn là người bấm đồng ý.**

*Xây dựng kiến trúc hệ thống cho Universal Commerce Protocol (UCP) theo hướng mở và khả mở*

[![CI](https://github.com/ppkhang/ucp-architecture/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ppkhang/ucp-architecture/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-1f2937?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-1f2937?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-1f2937?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-1f2937?logo=redis&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-server-1f2937)

[UCP là gì?](#ucp-là-gì) · [Hiện thực](#hiện-thực-v11-đang-xây) · [Chạy thử](#chạy-thử) · [Luồng hoạt động](#luồng-hoạt-động) · [STATIX](#sàn-thử-nghiệm-statix) · [Medusa](#sàn-thử-nghiệm-medusa) · [ADR](docs/adr/) · [API spec](specs/openapi.yaml)

**Đồ Án 2** · HK2 2025-2026 · Khoa Công nghệ Phần mềm, UIT - VNU<br>
**Sinh viên:** Phạm Phú Khang (23520706) · **GVHD:** ThS. Nguyễn Công Hoan

</div>

---

## UCP là gì?

UCP là giao thức chuẩn mở cho phép AI Agent tương tác với các sàn thương mại điện tử (Shopify, Tiki, Shopee...) để thực hiện nghiệp vụ mua sắm thay người dùng. UCP giải quyết vấn đề: mỗi sàn có API riêng, AI Agent phải tích hợp riêng từng sàn — tốn thời gian và không scale.

| Protocol, không phải app | Human-in-the-loop | Mở và khả mở |
|:---:|:---:|:---:|
| UCP là specification + reference implementation | Agent không tự đặt hàng, User phải xác nhận | Thêm sàn/service mới mà không sửa code cũ |

## Kiến trúc

```
AI Agent → UCP Gateway → Identity Service
                       → Catalog Service
                       → Trade Service → Payment Service (Mock)
                       → Notification Service
```

| Thiết kế v1.0 | |
|---|---|
| **6 services** | Gateway, Identity, Catalog, Trade, Payment, Notification |
| **36 components** | trên tất cả service |
| **18 API endpoints** | 16 đường dẫn HTTP, Hybrid REST + JSON-RPC, 18 error codes |
| **5 databases** | DB per service (data isolation), 17 tables |
| **13 containers** | Docker Compose: 6 service, 5 PostgreSQL, Redis, RabbitMQ |
| **Phân tích** | 41 domain events, 25 business rules, 13 rủi ro, 9 use cases |

## v1.1 (đề xuất, 11/2026)

Sau khi bảo vệ, thiết kế v1.0 được chạy thử với các kịch bản lỗi (2 Agent mua món hàng cuối, timeout sau khi trả tiền, Agent tự xác nhận đơn, RabbitMQ hoặc Redis ngừng hoạt động...). Kết quả và thiết kế sửa ở [`docs/UCP_v1.1_Addendum.md`](docs/UCP_v1.1_Addendum.md):

- **Phần A:** 19 điểm đính chính (số liệu và tên gọi lệch nhau giữa các phần).
- **Phần B:** 18 điểm yếu thiết kế. Nguyên nhân gốc: Trade coi tồn kho, giá và đơn hàng là dữ liệu của UCP, trong khi sàn mới là bên nắm chúng.
- **Phần C:** thiết kế v1.1, sàn là nguồn sự thật, kèm [ADR-006 đến ADR-010](docs/adr/). Sau đó thêm ADR-011 (đợt bán, v1.2) và ADR-012 (khóa API mồi, v1.2.1).
- **Phần D:** thứ tự hiện thực nếu xây UCP thành phần mềm chạy được.

v1.1 là thiết kế sau bảo vệ, không thuộc báo cáo đã nộp. Đang hiện thực từng bước, xem mục [Hiện thực v1.1](#hiện-thực-v11-đang-xây). Thay đổi từng file ở [`CHANGELOG.md`](CHANGELOG.md).

## Hiện thực v1.1 (đang xây)

> [!WARNING]
> **Đang xây, chưa dùng được thật.** Bước 1 đến 10 xong, bước 11 (deploy) hoãn, chưa có ngày; chưa có demo công khai trước Drop 001 (20/12/2026). Có 3 sàn: sàn giả (`mock_platform/`), [STATIX](#sàn-thử-nghiệm-statix) và [Medusa](#sàn-thử-nghiệm-medusa). Với STATIX và Medusa, xem hàng, liên kết tài khoản, đặt, trả (giả), hủy và webhook đều chạy thử được trên máy. Nối với Claude: xem phần MCP server bên dưới.

Hiện thực theo `docs/UCP_v1.1_Addendum.md` phần D (thứ tự xây 11 bước). Python 3.12, FastAPI, modular monolith.

| Bước | Nội dung | Trạng thái |
|------|----------|------------|
| 1 | Khung repo, Docker Compose (Postgres, Redis), `/health`, CI | Xong |
| 2 | [`specs/openapi.yaml`](specs/openapi.yaml), enum 23 mã lỗi | Xong |
| 3 | Mock platform (OAuth, hold, đơn hàng, webhook có chữ ký) | Xong |
| 4 | Identity: đăng ký agent, API key, `/v1/auth/token` (JWT 5 phút), UserLink qua OAuth của shop giả | Xong |
| 5 | Catalog: tìm kiếm, chi tiết, giá, tồn kho qua adapter của shop giả (UC-01) | Xong |
| 6 | Trade: tạo checkout, trang xác nhận của user, `confirm_order`, webhook, đơn `placed` (lát cắt đầu tiên từ đầu đến cuối) | Xong |
| 7 | Độ tin cậy: outbox, ExpiryWorker, OrderSyncWorker (đối soát + poll đơn), làm mới token nền tảng, retry idempotency kẹt | Xong |
| 8 | Notification: log event theo từng agent, SSE `/v1/events/stream`, phát lại `/v1/events?after=` | Xong |
| 9 | Hủy đơn (đơn đã trả tiền qua trang xác nhận; bấm đồng ý là thực hiện luôn), `select_shipping_method`, `apply_promotion`, `extend_checkout`, `cancel_checkout`, BR-26 | Xong |
| 10 | MCP server (`mcp_server/`): 16 tool, stdio và Streamable HTTP có OAuth | Xong. Đã thử trong Claude chat qua custom connector; thay đổi cuối (bấm đồng ý là thực hiện luôn) mới qua test tự động |
| 11 | Deploy | Hoãn, chưa có ngày |

Sau bước 10 đã thêm (xem [`CHANGELOG.md`](CHANGELOG.md)):

- **Đợt bán (ADR-011, v1.2):** intent `watch_drop` và `unwatch_drop` (chỉ cần `read_catalog`), DropWatcher, `availability_type: upcoming`. Mới chạy với sàn giả: STATIX chưa gửi dữ liệu `drop`.
- **Tìm kiếm nhiều sàn:** `GET /v1/products` nhận `platform_id` là danh sách tối đa 5 sàn cách nhau bằng dấu phẩy, kết quả gộp và có `partial: true` khi một sàn không trả lời. Chi tiết, giá và tồn kho vẫn một sàn.
- **Khóa API mồi (ADR-012, v1.2.1):** khóa mồi lưu dạng hash, trúng mồi trả y như khóa sai và ghi cảnh báo (bảng `identity.honeytoken_hits`, một dòng log có giới hạn tần suất). Tạo và xem bằng `python -m ucp.tools.honeytoken new --planted-at "<nơi đặt>"` và `hits`. Chỉ đặt khóa mồi khi deploy.

- **Giới hạn tốc độ và quota (v1.2 phần C):** mỗi Agent tối đa 60 lời gọi mỗi phút (`RATE_LIMIT_PER_MINUTE`, 429 `UCP_RATE_LIMITED`) và 1000 `POST /v1/intent` mỗi ngày UTC (`DAILY_INTENT_QUOTA`, 429 `UCP_QUOTA_EXCEEDED`), đếm trong Redis, kèm header `Retry-After`. **Cần Redis** (`REDIS_URL`) để chạy UCP và test. Redis ngừng thì lời gọi đọc dùng bộ đếm trong tiến trình, còn `POST /v1/intent` bị từ chối 503.
- **Độ tin cậy bổ sung:** outbox có dead-letter (`python -m ucp.tools.outbox dead` và `retry`), token sàn bị từ chối 401 thì làm mới một lần rồi gọi lại, đơn bị sàn từ chối khi đối soát để lại dấu vết ở `trade.order_refusals`. Chi tiết ở mục [Luồng hoạt động](#luồng-hoạt-động).

### Chạy thử

```bash
cp .env.example deploy/.env   # rồi đặt POSTGRES_PASSWORD, MOCK_WEBHOOK_SECRET, JWT_SECRET, TOKEN_KEY
python -c "import secrets;print(secrets.token_urlsafe(48))"                                 # giá trị cho JWT_SECRET
python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"    # giá trị cho TOKEN_KEY

docker compose -f deploy/docker-compose.yml up -d --build   # api :8000, mock platform :9000
curl localhost:8000/health
# giao diện shop giả (chỉ dùng trên máy, /_admin chưa có xác thực): http://localhost:9000  (thêm ?view=testing để hiện nút kiểm thử)

pip install -e ".[dev]"
pytest   # cần Postgres và Redis cùng chạy (docker compose up -d postgres redis)
```

**Chạy và kiểm thử:** test cần cả Postgres lẫn Redis. Redis db 15 là của test và bị xóa sạch mỗi lần chạy, đừng trỏ `REDIS_URL` vào db bạn cần giữ. Chạy một tiến trình `pytest` một lúc, vì các test dùng chung Postgres và Redis đó.

Compose không khởi động nếu thiếu `JWT_SECRET` hoặc `TOKEN_KEY`: hai khóa này không có giá trị mặc định công khai nữa. Chạy ngoài compose mà không đặt thì mỗi lần khởi động tự sinh khóa mới, nên token và tài khoản đã liên kết mất hiệu lực sau mỗi lần chạy lại. Luồng liên kết tài khoản chưa chạy được bên trong compose (api cần tách địa chỉ nội bộ và địa chỉ công khai của sàn giả); toàn bộ luồng mua hàng đã chạy đủ bằng `pytest` và uvicorn.

### Sàn thử nghiệm: STATIX

[STATIX](https://github.com/ppkhang/STATIX) là một cửa hàng riêng (Next.js, Postgres) bán các đợt hàng đánh số, được làm để thử UCP. Đây là sàn thứ hai sau sàn giả, nối qua adapter ở [`ucp/adapters/statix/`](ucp/adapters/statix/). STATIX chưa deploy và chỉ có thanh toán giả (không có tiền thật).

| Việc qua UCP với `platform_id=statix` | Trạng thái |
|---|---|
| Tìm kiếm, chi tiết sản phẩm, giá, tồn kho | Xong |
| Liên kết tài khoản (OAuth), báo giá, phí giao hàng | Xong |
| Giữ chỗ (checkout), gia hạn, nhả | Xong. Mỗi sản phẩm một số cho mỗi người, giữ khoảng 10 phút |
| Đặt đơn, trả tiền (giả), xem đơn | Xong. STATIX báo qua webhook có chữ ký; mất webhook thì UCP tự hỏi lại trong khoảng 30 giây |
| Hủy đơn | Xong. Chưa trả tiền thì hủy ngay; đã trả thì user đồng ý trên trang xác nhận, số bị loại và có hoàn tiền |

Đã chạy thử qua UCP API (REST) với STATIX trên máy, cả hai app cùng chạy; chưa thử từ Agent qua MCP. Mỗi sàn có circuit breaker riêng (5 lần lỗi liên tiếp thì từ chối 15 giây). Chưa làm: thanh toán thật, chọn địa chỉ trên trang xác nhận (STATIX dùng địa chỉ mặc định của user), hoàn tiền nhiều bước.

Cấu hình (`.env`): `STATIX_CLIENT_SECRET` và `STATIX_WEBHOOK_SECRET` phải bằng `UCP_CLIENT_SECRET` và `UCP_WEBHOOK_SECRET` của STATIX; bỏ trống thì liên kết hoặc webhook STATIX bị tắt.

Chạy thử: bật STATIX theo README của nó (mặc định cổng 3000), đặt `STATIX_BASE_URL` trong `.env` nếu khác `http://localhost:3000`, rồi gọi `/v1/products?platform_id=statix`.

### Sàn thử nghiệm: Medusa

Shop Medusa tự dựng để thử UCP, là sàn thứ ba, nối qua adapter ở [`ucp/adapters/medusa/`](ucp/adapters/medusa/). Shop là một dự án riêng, không nằm trong repo này; thanh toán chỉ là giả.

| Việc qua UCP với `platform_id=medusa` | Trạng thái |
|---|---|
| Tìm kiếm, chi tiết sản phẩm | Xong |
| Liên kết tài khoản (OAuth) | Xong |
| Checkout, đặt đơn, trả tiền (giả), xem đơn, tra theo khóa idempotency | Xong. Không giữ hàng: đề xuất ghi "không đảm bảo tồn kho", `create_checkout` có thể trả `UCP_INSUFFICIENT_STOCK` |
| Hủy đơn | Xong. Chưa trả tiền thì hủy ngay; đã trả thì user đồng ý trên trang xác nhận và được hoàn tiền |
| Webhook | Xong. Có chữ ký; mất webhook thì UCP tự hỏi lại trong khoảng 30 giây |

UCP không lưu địa chỉ: giao hàng dùng địa chỉ mặc định trong tài khoản Medusa của user; chưa có thì shop từ chối (`UCP_FORBIDDEN`) và user phải thêm địa chỉ trong shop. Medusa không phải sàn bán theo đợt.

Cấu hình (`.env`): `MEDUSA_BASE_URL` (mặc định `http://localhost:9100`), `MEDUSA_PUBLISHABLE_KEY` (bỏ trống thì tắt Medusa), `MEDUSA_CLIENT_ID`, `MEDUSA_CONFIRM_CLIENT_ID`, `MEDUSA_CLIENT_SECRET` (bỏ trống thì tắt liên kết), `MEDUSA_WEBHOOK_SECRET` (bỏ trống thì từ chối webhook).

Chạy thử: bật shop Medusa theo README của nó (cổng 9100), điền các giá trị trên vào `.env`, rồi gọi `/v1/products?platform_id=medusa`.

### MCP server (nối Claude với UCP)

Chạy UCP trên máy (không qua compose). Đặt `JWT_SECRET` và `TOKEN_KEY` trong `.env` ở thư mục gốc, bật Postgres, rồi mở 2 terminal (PowerShell):

```powershell
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d postgres
$env:MOCK_WEBHOOK_URL="http://127.0.0.1:8000/v1/platform-events/mock"; .venv\Scripts\python -m uvicorn mock_platform.main:app --port 9000
$env:WORKERS_INTERVAL_SECONDS="2"; .venv\Scripts\python -m uvicorn ucp.api.main:app --port 8000
```

`WORKERS_INTERVAL_SECONDS` phải lớn hơn 0 thì event mới đến Agent. Cài và tạo Agent một lần (ghi dòng `UCP_API_KEY=...` in ra vào `.env`):

```powershell
.venv\Scripts\python -m pip install -e ".[dev,mcp]"
.venv\Scripts\python -m mcp_server register
```

**Cục bộ (stdio), cho Claude Code.** Chạy ở thư mục gốc của repo:

```powershell
claude mcp add ucp --env UCP_API_KEY=<khóa> -- D:\VSCode\UCP\.venv\Scripts\python.exe -m mcp_server
```

**Custom connector (HTTP + OAuth).** Connector gọi từ máy chủ của Anthropic nên cần địa chỉ HTTPS công khai. Chỉ MCP server cần công khai; UCP, sàn giả và trang xác nhận vẫn ở `localhost` (mở trên chính máy này).

1. Mở tunnel: `cloudflared tunnel --url http://127.0.0.1:8765`, lấy địa chỉ `https://….trycloudflare.com`.
2. Đặt `MCP_PUBLIC_URL` (địa chỉ đó) và `MCP_OWNER_PASSWORD` (từ 12 ký tự) trong `.env`, chạy `.venv\Scripts\python -m mcp_server http`.
3. Trong Claude, thêm custom connector với URL `<địa chỉ>/mcp`, đăng nhập bằng mật khẩu chủ.
4. Demo xong thì tắt tunnel. Server giữ đăng nhập trong bộ nhớ: khởi động lại thì phải thêm connector lại.

Cấu trúc: `ucp/` (API, adapter của từng sàn ở `ucp/adapters/`), `mock_platform/` (sàn giả), `mcp_server/` (MCP), `specs/openapi.yaml` (hợp đồng API), `deploy/` (compose), `tests/`.

## Luồng hoạt động

Mô tả những gì code đang làm (không phải thiết kế v1.0). Chỗ nào code khác tài liệu thì ghi "(code)". Quy tắc gốc ở [`AGENTS.md`](AGENTS.md) mục 3 và [ADR-006 đến ADR-012](docs/adr/).

### 1. Các lớp và module

<details>
<summary>Xem sơ đồ và chi tiết</summary>

Một tiến trình FastAPI (modular monolith). Mỗi context có schema Postgres riêng, không join chéo schema. Module nói chuyện qua hàm service hoặc event.

```mermaid
flowchart LR
    Agent["AI Agent"] --> MCP["MCP server"]
    MCP -->|"HTTP /v1"| GW
    subgraph UCP["UCP api"]
        GW["Gateway: JWT, rate limit, quota"]
        ID["identity"]
        CA["catalog"]
        TR["trade"]
        NO["notification"]
        WK["workers: expiry, order sync, drop watcher, relay"]
    end
    GW --> ID
    GW --> CA
    GW --> TR
    GW --> NO
    GW -.-> RD[("Redis: bộ đếm")]
    ID --> PG[("PostgreSQL: schema identity, catalog, trade, notification")]
    TR --> PG
    CA --> PG
    NO --> PG
    TR -->|"outbox"| NO
    CA -->|"outbox"| NO
    WK --> TR
    WK --> CA
    TR --> AD["adapters: mỗi sàn một timeout và breaker"]
    CA --> AD
    ID --> SH
    AD --> SH["Sàn: mock, statix, medusa"]
    SH -->|"webhook có chữ ký"| TR
```

- Schema thật trong code là `identity`, `catalog`, `trade`, `notification`. Module `payment` chưa có (code): UCP chỉ lưu `payment_status` và `refund_ref` trong `trade.orders`.
- `outbox` có ở hai schema (`trade`, `catalog`). Relay đưa event sang `notification.record` trong cùng tiến trình, chưa có RabbitMQ.
- Worker chạy trong tiến trình api khi `WORKERS_INTERVAL_SECONDS` lớn hơn 0. Thứ tự mỗi vòng: expiry, order sync, drop watcher, outbox relay. Một worker lỗi không chặn worker khác.
- Mỗi sàn có timeout 3 giây, connection pool và circuit breaker riêng: 5 lỗi liên tiếp thì từ chối nhanh 15 giây, sau đó cho một request thử. Chỉ lỗi kết nối, timeout và 5xx được tính. Trạng thái breaker nằm trong từng tiến trình (code).

</details>

### 2. Xác thực và gateway

<details>
<summary>Xem sơ đồ và chi tiết</summary>

API key đổi lấy JWT sống 5 phút. Mỗi lời gọi kiểm tra lại agent trong Postgres và đếm giới hạn trong Redis.

```mermaid
sequenceDiagram
    participant A as Agent
    participant G as UCP api
    participant D as Postgres
    A->>G: POST /v1/auth/token kèm X-API-Key
    G->>D: tìm agent theo hash của khóa
    alt khóa đúng và agent active
        G-->>A: JWT 5 phút và danh sách quyền
    else khóa sai
        G-->>A: 401 UCP_UNAUTHORIZED
    else khóa mồi honeytoken
        G-->>A: 401 UCP_UNAUTHORIZED giống khóa sai
        G->>D: ghi lần trúng mồi sau khi đã trả lời
    end
```

```mermaid
flowchart TD
    Call["Lời gọi có Bearer JWT"] --> J{"JWT hợp lệ và agent active"}
    J -->|"không"| E1["401 hoặc UCP_SESSION_EXPIRED hoặc UCP_AGENT_SUSPENDED"]
    J -->|"có"| R{"Đếm 60 mỗi phút"}
    R -->|"vượt"| E2["429 UCP_RATE_LIMITED kèm Retry-After"]
    R -->|"ổn"| I{"Là POST /v1/intent"}
    I -->|"không"| OK["xử lý lời gọi đọc"]
    I -->|"có"| Q{"Redis còn sống"}
    Q -->|"không"| E3["503 UCP_PLATFORM_UNAVAILABLE"]
    Q -->|"có"| Q2{"Đếm 1000 mỗi ngày UTC"}
    Q2 -->|"vượt"| E4["429 UCP_QUOTA_EXCEEDED kèm Retry-After"]
    Q2 -->|"ổn"| K["kiểm tra Idempotency-Key rồi chạy intent"]
```

- API key chỉ cho `read_catalog`. Có UserLink đang `active` thì thêm `view_order`, `create_order`, `cancel_order`.
- Token của trang xác nhận (có claim `purpose`) dùng chung khóa ký nhưng bị từ chối như phiên agent.
- Redis ngừng: lời gọi đọc dùng bộ đếm trong tiến trình (mỗi instance đếm riêng), `POST /v1/intent` bị từ chối 503 vì ghi tiền không được chạy khi không có bộ đếm chung. Sau một lỗi Redis, UCP bỏ qua Redis 5 giây thay vì chờ timeout từng request.
- Header `Retry-After` lấy từ `details.retry_after` của lỗi: tới hết phút, tới hết ngày UTC, hoặc 5 giây khi Redis ngừng.
- Khóa mồi (ADR-012): chỉ tra sau khi khóa thật không khớp. Câu trả lời giống hệt khóa sai; ghi nhận (bảng `identity.honeytoken_hits`, tối đa một dòng log mỗi 10 phút cho mỗi mồi và nguồn) chạy sau khi đã trả lời. Nguồn là địa chỉ kết nối, không tin `X-Forwarded-For`.

</details>

### 3. Liên kết tài khoản (OAuth với sàn)

<details>
<summary>Xem sơ đồ và chi tiết</summary>

```mermaid
sequenceDiagram
    participant A as Agent
    participant G as UCP api
    participant U as User
    participant S as Sàn
    A->>G: POST links với platform_id
    G-->>A: auth_url có state một lần dùng
    A->>U: đưa auth_url
    U->>S: đăng nhập và đồng ý tại sàn
    S-->>U: chuyển về /oauth/callback kèm code và state
    U->>G: GET /oauth/callback
    G->>S: đổi code lấy access và refresh token
    G->>S: GET me lấy id người dùng
    G->>G: mã hóa token lưu riêng với UserLink
    G-->>U: trang đã liên kết
```

1. State bắt đầu bằng `l_` (liên kết) hoặc `c_` (trang xác nhận). Callback dùng tiền tố để chọn identity hay trade. State dùng một lần, link `pending` sống 10 phút.
2. Token sàn mã hóa bằng Fernet (`TOKEN_KEY`) và nằm ở `identity.platform_tokens`, tách khỏi `identity.user_links`. Không bao giờ trả ra hay ghi log.
3. Gọi sàn bằng access token sắp hết hạn thì UCP làm mới trước: đổi refresh token lấy cặp mới, thay cả hai (sàn xoay refresh token). Dòng token bị khóa suốt lúc gọi để hai request không cùng dùng một refresh token.
4. Sàn trả 401 cho token mà UCP tưởng còn hạn: adapter hỏi identity (`renew_rejected`) làm mới đúng link một lần rồi gọi lại với cùng Idempotency-Key. Chỉ token UCP đã thấy trong bộ nhớ (4096 token gần nhất) mới làm mới được; sau khi khởi động lại thì trả `UCP_LINK_EXPIRED` như cũ.
5. Refresh token chết (`INVALID_GRANT`): link thành `expired`, trả `UCP_LINK_EXPIRED`, user liên kết lại. `INVALID_CLIENT` là lỗi cấu hình của UCP, trả 500, không đụng vào link.
6. `TOKEN_KEY` đổi hoặc mất thì token không giải mã được: `UCP_LINK_EXPIRED` nhưng link không bị đánh dấu hết hạn, khôi phục khóa là mọi link dùng lại được.
7. Hủy liên kết (`DELETE .../links/{id}`) xóa token ngay; lời gọi tiếp theo của agent bị từ chối `UCP_NO_USER_LINK`.

</details>

### 4. Tìm kiếm, sản phẩm và đợt bán

<details>
<summary>Xem sơ đồ và chi tiết</summary>

```mermaid
flowchart TD
    Q["GET /v1/products?platform_id=a,b"] --> N{"Mấy sàn"}
    N -->|"một"| S1["hỏi một sàn, lỗi của sàn là câu trả lời"]
    N -->|"2 đến 5"| P["hỏi song song, mỗi sàn timeout và breaker riêng"]
    P --> F{"Sàn nào không trả lời"}
    F -->|"một vài sàn"| PT["gộp kết quả, partial là true"]
    F -->|"không sàn nào"| ER["lỗi UCP_PLATFORM_UNAVAILABLE"]
    F -->|"không sàn nào lỗi"| AL["gộp kết quả, partial là false"]
    S1 --> L["lọc category và max_price, rồi phân trang"]
    PT --> L
    AL --> L
```

- Tìm kiếm luôn hỏi sàn trực tiếp; chưa có cache (code). Chi tiết, giá và tồn kho (`/v1/products/{id}`, `/price`, `/stock`) chỉ một sàn mỗi lần. Tồn kho chỉ để hiển thị, sàn quyết định lúc checkout.
- Một lỗi khác `UCP_PLATFORM_UNAVAILABLE` ở một sàn (ví dụ sàn không tồn tại) làm cả lời gọi lỗi, không thành `partial`.
- `availability_type`: `in_stock`, `partial`, `out_of_stock`, hoặc `upcoming` khi sản phẩm là đợt bán chưa mở. Trạng thái đợt bán luôn là của sàn (`scheduled` thành `upcoming`, `public` thành `open`...), không tính theo đồng hồ của UCP.

</details>

### 5. Checkout đến đơn hàng (UC-02)

<details>
<summary>Xem sơ đồ và chi tiết</summary>

Luồng chính. Phần 1: tạo đề xuất và user đồng ý.

```mermaid
sequenceDiagram
    participant A as Agent
    participant T as Trade
    participant S as Sàn
    participant U as User
    A->>T: intent create_checkout kèm Idempotency-Key
    T->>T: kiểm tra UserLink và giới hạn BR-26
    T->>S: createCheckout, sàn giữ hàng nếu hỗ trợ
    S-->>T: tổng tiền cuối và hạn giữ
    T->>T: lưu proposal, proposal_hash, expires_at
    T-->>A: proposal, confirm_url, expires_at
    A->>U: đưa confirm_url
    U->>T: GET /v1/confirm/id
    T-->>U: chuyển sang đăng nhập tại sàn, state c_
    U->>S: đăng nhập bằng tài khoản sàn
    S-->>U: về /oauth/callback
    U->>T: callback
    T-->>U: trang hiện snapshot đã lưu và nút đồng ý
```

1. `expires_at` là giá trị nhỏ hơn của TTL checkout (30 phút) và hạn giữ hàng của sàn. Sàn không giữ hàng (Medusa) thì `proposal.stock_guaranteed` là `false` và trang ghi "Stock is not guaranteed by the shop".
2. BR-26: tối đa 3 checkout đang mở cho mỗi tài khoản sàn, tính chung mọi agent (khóa advisory theo tài khoản để hai agent không cùng lấy chỗ cuối). Ba checkout liên tiếp hết hạn thì bị chặn 10 phút. Cả hai trả `UCP_QUOTA_EXCEEDED`.
3. Trang xác nhận chỉ hiện snapshot UCP đã lưu (đã escape), không bao giờ hiện thứ Agent gửi. Callback phải đăng nhập ra đúng tài khoản sàn đã liên kết, nếu không `UCP_FORBIDDEN`. Token sàn của lần đăng nhập này bị bỏ, chỉ lấy danh tính.
4. Trang ký một token 10 phút gồm checkout, user, `proposal_hash` và `purpose`. Token `confirm` không bao giờ dùng được cho việc hủy và ngược lại.
5. (code) Trang xác nhận của UCP không có bước chọn địa chỉ như `AGENTS.md` mục 3 nói. STATIX và Medusa dùng địa chỉ mặc định của user ở sàn.

Phần 2: bấm đồng ý, đặt đơn, thanh toán.

```mermaid
sequenceDiagram
    participant U as User
    participant T as Trade
    participant S as Sàn
    participant A as Agent
    U->>T: POST /v1/confirm, bấm đồng ý
    T->>T: ghi xác nhận gắn với hash và user
    T->>S: getQuote kiểm tra giá
    T->>T: dùng hết xác nhận và tạo dòng order trong một giao dịch
    T->>S: placeOrder với khóa của UCP
    S-->>T: order pending_payment và payment_url
    T-->>U: chuyển sang trang thanh toán của sàn
    U->>S: trả tiền
    S->>T: webhook order.paid có chữ ký
    T->>T: pending_payment sang placed, ghi outbox OrderPlaced
    A->>T: confirm_order kèm Idempotency-Key
    T-->>A: trả lại order đã có và payment_url
```

6. Bấm đồng ý chạy đúng `confirm_order` như intent của Agent (ADR-007, sửa đổi 25/11/2026), với khóa riêng `page-<checkout_id>`. Khóa chuyển sang sàn có tiền tố agent (`agent_id:khóa`) vì khóa của sàn là toàn cục.
7. Thứ tự kiểm tra: UserLink còn sống, giá. Giá sàn báo cao hơn proposal thì `UCP_PRICE_CHANGED` và xác nhận chưa bị dùng; giá thấp hơn hoặc bằng thì đặt tiếp.
8. Xác nhận bị tiêu thụ bằng một câu `UPDATE` điều kiện: đã xác nhận, chưa dùng, `confirmed_hash = proposal_hash`, `confirmed_user = platform_user`, checkout còn `open` và chưa hết hạn. Không khớp thì `UCP_CONFIRMATION_REQUIRED`. Một xác nhận dùng được đúng một lần.
9. Agent gọi `confirm_order` sau khi trang đã đặt thì nhận lại đơn đó (không đặt lần hai). Trang bị lần bấm thứ hai hay agent đến trước cũng vậy. MCP `confirm_order` với `wait_for_user=true` thử lại mỗi 5 giây tới 50 giây trong lúc user chưa bấm.
10. Mất webhook: OrderSyncWorker hỏi lại sàn (`getOrder`) cho đơn đang hoạt động sau tối thiểu 30 giây kể từ lần chạm gần nhất, rồi áp trạng thái qua cùng hàm `apply_status` như webhook.
11. Webhook: kiểm chữ ký HMAC trên byte thô, timestamp lệch quá 5 phút bị từ chối, event ID trùng thì bỏ (`trade.platform_events`). Webhook đến trước khi UCP kịp ghi `platform_order_id` thì không ghi nhận, sàn gửi lại hoặc worker bắt kịp.
12. Trạng thái đơn chỉ đổi theo bảng chuyển trạng thái (xem mục 9). Nếu cache bỏ lỡ vài bước, UCP đi theo đường ngắn nhất và sinh event cho từng bước.

Đường timeout khi đặt đơn (luật cứng 5: không gửi lại mù quáng):

```mermaid
flowchart TD
    P["placeOrder với khóa"] --> R{"Kết quả"}
    R -->|"có đơn"| OK["lưu platform_order_id, reconciling là false"]
    R -->|"timeout"| G["getOrder theo khóa idempotency"]
    G -->|"có đơn"| OK
    G -->|"chưa có"| W["đơn giữ reconciling"]
    W --> SW["OrderSyncWorker sau 30 giây"]
    SW --> G2["getOrder theo khóa rồi mới đặt lại cùng khóa"]
    G2 --> R
    R -->|"sàn từ chối hết hàng hết hạn không tìm thấy hoặc yêu cầu sai"| D["xóa dòng order, ghi trade.order_refusals"]
    D --> F["checkout thành failed, phát CheckoutCancelled"]
```

- Chỉ bốn mã được coi là sàn từ chối hẳn: `UCP_INSUFFICIENT_STOCK`, `UCP_CHECKOUT_EXPIRED`, `UCP_NOT_FOUND`, `UCP_BAD_REQUEST`. Lỗi khác (sàn không trả lời, breaker mở) giữ đơn ở `reconciling` để thử lại.
- Dòng order bị xóa nhưng `trade.order_refusals` giữ vết: khóa, mã lỗi và lời của sàn. Checkout giữ `failure_code`, và các lệnh sau trả đúng lý do đó thay vì "hết hạn".
- Đơn `reconciling` bị `cancel_order` từ chối (`UCP_BAD_REQUEST`, thử lại sau); trang xác nhận khi đó dặn user đừng mua lại.

</details>

### 6. Hủy đơn (UC-03)

<details>
<summary>Xem sơ đồ và chi tiết</summary>

```mermaid
flowchart TD
    C["intent cancel_order"] --> L["UserLink còn sống"]
    L --> G["getOrder trực tiếp từ sàn, không tin cache"]
    G --> X{"Trạng thái ở sàn"}
    X -->|"đã cancelled"| DN["cập nhật cache, trả kết quả"]
    X -->|"pending_payment và chưa trả"| UP["cancelOrder only_if_unpaid"]
    X -->|"đã hoặc đang trả"| NC["cần xác nhận của user"]
    UP -->|"sàn hủy xong và báo user"| DN2["confirmed_by_user là false"]
    UP -->|"sàn báo đã trả"| NC
    NC --> RQ["tạo cancel_request, UCP_CONFIRMATION_REQUIRED kèm confirm_url"]
    RQ --> AG["user đăng nhập, xem snapshot, đồng ý"]
    AG --> CX["cancelOrder với khóa của UCP"]
    CX -->|"thành công"| DN3["cancelled, refund_ref nếu đã trả"]
    CX -->|"sàn từ chối"| CN["UCP_CANNOT_CANCEL"]
```

| | Đơn chưa trả tiền | Đơn đã hoặc đang trả tiền |
|---|---|---|
| Điều kiện | `pending_payment` và thanh toán `pending` hoặc `failed`, đọc trực tiếp từ sàn | mọi trường hợp khác còn hủy được |
| Cần user bấm | Không (ngoại lệ ADR-007) | Có, qua trang xác nhận |
| Sàn làm gì | Kiểm tra "chưa trả" và hủy trong một bước, rồi báo user | Hủy, hoàn tiền, trả `refund_ref` |
| Kết quả cho Agent | `confirmed_by_user: false` | `refund_ref` và `order_url` |

- Không từ chối dựa trên cache vì cache có thể cũ; chỉ sàn nói không. Sàn từ chối thì cancel request ghi `outcome = refused` và lần sau Agent nhận ngay `UCP_CANNOT_CANCEL`, không bắt user đồng ý lại.
- Cancel request sống 30 phút, snapshot gồm đơn, tên hàng và tổng tiền, không hiện `reason` của Agent. Xác nhận gắn với snapshot hash và user, và chỉ dùng một lần với một khóa; mất phản hồi thì thử lại cùng khóa đó.
- Hủy mà sàn trả timeout: UCP hỏi `getOrder`, thấy `cancelled` thì coi như xong, nếu chưa chắc thì báo lỗi để thử lại cùng khóa.
- Hoàn tiền: UCP chỉ lưu `refund_ref` (code: adapter chưa có `getRefund`), không thực hiện hoàn tiền (ADR-008).

</details>

### 7. Idempotency, outbox, expiry và event

<details>
<summary>Xem sơ đồ và chi tiết</summary>

```mermaid
flowchart TD
    I["POST /v1/intent kèm Idempotency-Key"] --> K{"Khóa đã có cho agent này"}
    K -->|"chưa có"| RUN["chèn dòng, chạy intent, lưu kết quả"]
    K -->|"có, body khác"| CF["UCP_IDEMPOTENCY_CONFLICT"]
    K -->|"có, đang chạy"| CF2["UCP_IDEMPOTENCY_CONFLICT"]
    K -->|"có, đã xong"| RP["trả lại kết quả đã lưu"]
    RUN -->|"lỗi"| FR["xóa khóa để agent thử lại"]
```

- Khóa là duy nhất theo từng agent, nhớ 24 giờ; một request treo (crash) quá 2 phút thì bị quên. Chỉ kết quả thành công được lưu: lỗi giải phóng khóa, và thử lại an toàn vì việc đặt đơn idempotent ở sàn qua khóa được chuyển tiếp.

```mermaid
sequenceDiagram
    participant T as Trade hoặc Catalog
    participant O as outbox
    participant R as Relay
    participant N as notification
    T->>O: ghi event cùng giao dịch với thay đổi trạng thái
    R->>O: lấy event chưa giao theo seq
    R->>N: gọi handler trong tiến trình
    N->>N: ghi notification.events theo agent, dedupe theo event id
    R->>O: đánh dấu đã giao
```

- Relay giữ thứ tự theo `seq`, mỗi schema một relay tại một thời điểm (khóa advisory). Handler lỗi thì tăng `attempts` và các event sau chờ.
- Dead-letter: sau 10 lần lỗi trải trên ít nhất 5 phút, event bị đặt riêng (`dead_at`, log ERROR) và các event sau đi tiếp, nên một event hỏng không chặn tin của mọi agent. Xem và thử lại: `python -m ucp.tools.outbox dead` và `python -m ucp.tools.outbox retry <schema> <event_id>`.
- ExpiryWorker đọc `expires_at` trong schema `trade`, không dùng broker nên vẫn chạy khi broker hỏng. Nó đánh dấu `expired` các checkout `open` hoặc `updating` quá hạn (lô 100, `SKIP LOCKED`), ghi `CheckoutExpired`, rồi nhả giữ hàng nếu còn sống (cố gắng hết sức, không được thì tự hết hạn ở sàn).
- Event cho agent: `GET /v1/events?after=<seq>` phát lại, `GET /v1/events/stream` là SSE. Mỗi agent có `seq` riêng tăng dần. Stream mới chỉ gửi event mới; `Last-Event-ID` nối lại sau seq đó; stream đóng sau 300 giây để client nối lại; heartbeat 15 giây. Quyền được kiểm lại ở mỗi lần poll, rút liên kết thì event đơn hàng bị ẩn.
- (code) Stream đọc log bằng polling mỗi 1 giây thay vì fanout theo từng instance trong addendum C5, nên mọi instance đều thấy mọi event mà không cần broker.
- Event hiện có: `OrderPlaced`, `OrderCancelled`, `OrderStatusChanged`, `PaymentFailed`, `CheckoutExpired`, `CheckoutCancelled`, `CheckoutExtended`, `ShippingMethodSelected`, và `DropOpened`, `DropSoldOut`, `DropClosed`, `DropRescheduled`.

</details>

### 8. Đợt bán (drop)

<details>
<summary>Xem sơ đồ và chi tiết</summary>

```mermaid
sequenceDiagram
    participant A as Agent
    participant C as Catalog
    participant W as DropWatcher
    participant S as Sàn
    participant N as notification
    A->>C: intent watch_drop chỉ cần read_catalog
    C->>S: getProduct kiểm tra là đợt bán
    C->>C: lưu catalog.drop_watches và next_check_at
    W->>C: đến hạn thì nhận các watch của sản phẩm
    W->>S: một lần getProduct cho mỗi sản phẩm mỗi vòng
    W->>C: đổi trạng thái thì ghi Drop vào catalog.outbox
    C->>N: relay đưa event vào nhật ký
    A->>N: GET /v1/events?after
```

- Mỗi agent theo dõi tối đa 20 đợt. Mọi người theo dõi cùng một sản phẩm dùng chung lịch, nên số lần hỏi sàn tính theo sản phẩm chứ không theo agent.
- Nhịp hỏi: 5 phút khi còn xa, 15 giây trong 10 phút cuối trước giờ mở, 30 giây sau khi mở; không bao giờ dưới 15 giây. MCP chờ hỏi UCP mỗi 5 giây để không ăn hết 60 lời gọi mỗi phút.
- Event `Drop*` đọc được với quyền `read_catalog`; mọi event khác cần `view_order`. Watch tự xóa khi đợt `sold_out` hoặc `closed`, hoặc sản phẩm biến mất (tính như `closed`).
- Mua vẫn cần UserLink và bấm đồng ý như mọi đơn. Mới chạy với sàn giả (CHANGELOG): STATIX chưa gửi dữ liệu `drop`.

</details>

### 9. Máy trạng thái

<details>
<summary>Xem sơ đồ và chi tiết</summary>

Đơn (bảng `ORDER_TRANSITIONS`, mọi thứ ngoài bảng bị bỏ qua):

```mermaid
stateDiagram-v2
    [*] --> pending_payment
    [*] --> pre_ordered
    pending_payment --> placed: webhook paid
    pending_payment --> cancelled
    pre_ordered --> processing
    pre_ordered --> cancelled
    placed --> processing
    placed --> cancelled
    processing --> shipped
    processing --> cancelled
    shipped --> delivered
    delivered --> [*]
    cancelled --> [*]
```

Thanh toán (cột `payment_status` trong `trade.orders`) và hoàn tiền:

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> succeeded
    pending --> failed
    failed --> succeeded: trả lại
    succeeded --> [*]
```

```mermaid
stateDiagram-v2
    [*] --> initiated
    initiated --> completed
    initiated --> failed
    completed --> [*]
    failed --> [*]
```

Checkout (cột `status` trong `trade.checkouts`):

```mermaid
stateDiagram-v2
    [*] --> open
    open --> updating: đổi giao hàng, mã giảm, gia hạn, hủy
    updating --> open: xong
    open --> expired: quá hạn
    updating --> expired: quá hạn
    updating --> cancelled: agent hủy
    open --> failed: sàn từ chối đơn
    expired --> [*]
    cancelled --> [*]
    failed --> [*]
```

- (code) Máy trạng thái thanh toán trong `AGENTS.md` mục 7 có `processing` và `failed_final` (thử lại tối đa 3 lần); code chỉ có `pending`, `succeeded`, `failed`. Hoàn tiền: UCP chỉ giữ `refund_ref`, chưa theo dõi `initiated` hay `completed`. `reservation` cũng chưa là một cột riêng.
- Checkout dùng xong vẫn ở `open` với `consumed_at` được đặt; trạng thái đơn nằm ở `trade.orders`. Đổi giao hàng hay mã giảm giá tạo checkout mới ở sàn, snapshot và hash mới, và xác nhận cũ bị xóa. `extend_checkout` chỉ một lần, không vượt hạn giữ hàng.

</details>

### 10. So sánh ba sàn

<details>
<summary>Xem sơ đồ và chi tiết</summary>

| | mock | statix | medusa |
|---|---|---|---|
| Giữ hàng | Có, 600 giây | Có, khoảng 10 phút, mỗi sản phẩm một số cho mỗi người | Không. Proposal ghi "không đảm bảo tồn kho", `UCP_INSUFFICIENT_STOCK` có thể đến lúc tạo checkout |
| Địa chỉ giao | UCP không hỏi (code) | Địa chỉ mặc định của user ở STATIX | Địa chỉ mặc định ở Medusa, chưa có thì `UCP_FORBIDDEN` |
| Trang thanh toán | `/pay/{order}` của sàn giả, thành công hoặc thất bại theo chế độ thử | Thanh toán giả của STATIX | Trang thanh toán giả qua route `/ucp` |
| Hạn thanh toán | 1800 giây, quá hạn thì sàn tự hủy (webhook `order.cancelled`) | Do STATIX | Do Medusa |
| Hủy chưa trả | `only_if_unpaid` nguyên tử, user nhận cảnh báo | Hủy ngay | Hủy ngay, một bước dưới khóa |
| Hủy đã trả | User đồng ý, có `refund_ref` | User đồng ý, số bị loại, có hoàn tiền | User đồng ý, hoàn tiền trước rồi hủy |
| Webhook | Có chữ ký, chế độ `webhook_error` cố ý ký sai | Có chữ ký (`x-statix-*`) | Có chữ ký (`x-medusa-*`). (code) `capabilities()` của adapter ghi `webhooks: false` |
| Đợt bán | Có (`/_admin/products/{id}/drop`) | Adapter đã ánh xạ, nhưng STATIX chưa gửi dữ liệu `drop` | Không |
| Ánh xạ trạng thái | Dùng nguyên | Dùng lại adapter của mock, thêm `CAP_REACHED` thành `UCP_MAX_PER_USER` | `canceled` thành `cancelled`, đã trả thành `placed`, còn lại `pending_payment`. Thanh toán `succeeded`, `failed` hoặc `pending` suy ra từ cờ `paid` và `payment_failed` |

Chế độ thử của sàn giả: `always_succeed`, `always_fail`, `random`, `webhook_error`, `slow`. Adapter STATIX và Medusa kế thừa adapter của sàn giả, nên cùng khung gọi, breaker và cách đổi mã lỗi.

</details>

## Deliverables

<details>
<summary><b>Architecture</b></summary>

| File | Mô tả |
|------|-------|
| `docs/adr/` | 12 ADR dạng Markdown (001 đến 005 của v1.0, 006 đến 010 đề xuất v1.1, 011 v1.2, 012 v1.2.1) |
| `deliverables/ADRs.docx` | Bản Word của các ADR |
| `deliverables/C4Model.docx` | C4 Level 1 đến 3, Level 4 cho extension interfaces |
| `deliverables/Bounded Context Map.docx` | Context map giữa 6 Bounded Context |
| `deliverables/APISpec.docx`, `specs/APISpecs.md` | 18 endpoints, 18 error codes, thay đổi v1.1 |
| `deliverables/RiskAnalysis.docx` | 13 rủi ro, Risk Matrix, rủi ro mới v1.1 |
| `deliverables/ProtocolComparison.docx` | So sánh MCP, OpenAPI, GraphQL |

</details>

<details>
<summary><b>Business Analysis</b></summary>

| File | Mô tả |
|------|-------|
| `deliverables/CungCoNenTang.docx` | Nghiên cứu nền tảng: thị trường, khách hàng, BMC |
| `deliverables/Vision + Stake Analysis + Cap Map.docx` | Vision, stakeholder, Capability Map |
| `deliverables/BizArch.docx` | Value Stream, quy trình, Business Objects, 25 Business Rules |
| `deliverables/ObjChain_KPI.docx` | Objective Chain và 16 KPI |
| `deliverables/PeopleSystemModel.docx` | 9 Use Cases, Roles/Permissions, State Tables, Decision Tables |
| `deliverables/ProjectCharter.docx` | Project Charter |

</details>

<details>
<summary><b>Data</b></summary>

| File | Mô tả |
|------|-------|
| `deliverables/DataModels.docx` | ERD, Data Dictionary (17 tables), Relationships |
| `deliverables/Domain Events.xlsx` | 41 domain events (sheet v1.1: 6 event đề xuất) |
| `deliverables/TraceabilityMatrix.xlsx` | UC → Service → Component → API → BR (sheet v1.1: ADR-006 đến 010) |
| `deliverables/ReportTable.docx` | 20 report |
| `deliverables/TechStack.xlsx` | Stack, design patterns, phương pháp |

</details>

<details>
<summary><b>Reference</b></summary>

| File | Mô tả |
|------|-------|
| `deliverables/DA2_23520706_PhamPhuKhang.pdf`, `.docx` | Báo cáo đồ án đầy đủ, đã sửa theo đính chính v1.0 và có mục 5.6 đề xuất v1.1 |
| `docs/UCP_Glossary.md` | Thuật ngữ |
| `docs/UCP_v1.1_Addendum.md`, `deliverables/UCP_v1.1_Addendum.docx` | Đính chính và đề xuất v1.1 |
| `diagrams/` | Toàn bộ diagram (BizArch, C4, Data, People & Systems) |

</details>

## Tech Stack
- **API:** Python / FastAPI
- **Database:** PostgreSQL 16 (5 instances)
- **Cache:** Redis 7
- **Message Broker:** RabbitMQ 3.13
- **Deployment:** Docker Compose (dev) / Kubernetes (production)

Đây là stack của thiết kế v1.0. Bản hiện thực v1.1 chạy một PostgreSQL với mỗi context một schema, RabbitMQ chỉ thêm khi có consumer thứ hai (xem ADR-010).

## ADR Summary
| ADR | Decision |
|-----|----------|
| ADR-001 | Hybrid Sync + Async (HTTP + RabbitMQ) |
| ADR-002 | Dual Auth (API Key + OAuth 2.1 + JWT) |
| ADR-003 | DB per Service |
| ADR-004 | Hybrid REST + JSON-RPC |
| ADR-005 | Payment Mock (Strategy Pattern) |
| ADR-006 | v1.1: Sàn là nguồn sự thật |
| ADR-007 | v1.1: Xác nhận của user nằm ngoài Agent |
| ADR-008 | v1.1: Sàn là merchant of record |
| ADR-009 | v1.1: Một gateway đa sàn dùng chung |
| ADR-010 | v1.1: Outbox, idempotency, ExpiryWorker |
| ADR-011 | v1.2: Hỗ trợ đợt bán (drop), theo dõi bằng `watch_drop` |
| ADR-012 | v1.2.1: Khóa API mồi (honeytoken) |

---

<div align="center"><sub>Đồ Án 2 · UIT · 2026</sub></div>
