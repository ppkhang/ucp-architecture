# UCP — Universal Commerce Protocol

> Xây dựng kiến trúc hệ thống cho Universal Commerce Protocol (UCP) theo hướng mở và khả mở

![Python 3.12](https://img.shields.io/badge/Python-3.12-1f2937?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-1f2937?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-1f2937?logo=postgresql&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-server-1f2937)

[UCP là gì?](#ucp-là-gì) · [Hiện thực v1.1](#hiện-thực-v11-đang-xây) · [Sàn thử nghiệm STATIX](#sàn-thử-nghiệm-statix) · [ADR](docs/adr/) · [API spec](specs/openapi.yaml)

**Đồ Án 2** — HK2 2025-2026 — Khoa Công nghệ Phần mềm, UIT - VNU

- **Sinh viên:** Phạm Phú Khang — 23520706
- **GVHD:** ThS. Nguyễn Công Hoan

---

## UCP là gì?

UCP là giao thức chuẩn mở cho phép AI Agent tương tác với các sàn thương mại điện tử (Shopify, Tiki, Shopee...) để thực hiện nghiệp vụ mua sắm thay người dùng. UCP giải quyết vấn đề: mỗi sàn có API riêng, AI Agent phải tích hợp riêng từng sàn — tốn thời gian và không scale.

**Core principles:**
- Protocol, không phải app — UCP là specification + reference implementation
- Human-in-the-loop — Agent không tự đặt hàng, User phải xác nhận
- Mở và khả mở — thêm sàn/service mới mà không sửa code cũ

## Kiến trúc

```
AI Agent → UCP Gateway → Identity Service
                       → Catalog Service
                       → Trade Service → Payment Service (Mock)
                       → Notification Service
```

- **6 services**: Gateway, Identity, Catalog, Trade, Payment, Notification
- **36 components** across all services
- **18 API endpoints** (16 đường dẫn HTTP): Hybrid REST + JSON-RPC, 18 error codes
- **5 databases**: DB per service (data isolation), 17 tables
- **13 containers** khi chạy Docker Compose: 6 service, 5 PostgreSQL, Redis, RabbitMQ
- **41 domain events**, **25 business rules**, **13 rủi ro**, **9 use cases**

## v1.1 (đề xuất, 11/2026)

Sau khi bảo vệ, thiết kế v1.0 được chạy thử với các kịch bản lỗi (2 Agent mua món hàng cuối, timeout sau khi trả tiền, Agent tự xác nhận đơn, RabbitMQ hoặc Redis ngừng hoạt động...). Kết quả và thiết kế sửa ở [`docs/UCP_v1.1_Addendum.md`](docs/UCP_v1.1_Addendum.md):

- **Phần A:** 19 điểm đính chính (số liệu và tên gọi lệch nhau giữa các phần).
- **Phần B:** 18 điểm yếu thiết kế. Nguyên nhân gốc: Trade coi tồn kho, giá và đơn hàng là dữ liệu của UCP, trong khi sàn mới là bên nắm chúng.
- **Phần C:** thiết kế v1.1, sàn là nguồn sự thật, kèm [ADR-006 đến ADR-010](docs/adr/). Sau đó thêm ADR-011 (đợt bán, v1.2) và ADR-012 (khóa API mồi, v1.2.1).
- **Phần D:** thứ tự hiện thực nếu xây UCP thành phần mềm chạy được.

v1.1 là thiết kế sau bảo vệ, không thuộc báo cáo đã nộp. Đang hiện thực từng bước, xem mục [Hiện thực v1.1](#hiện-thực-v11-đang-xây). Thay đổi từng file ở [`CHANGELOG.md`](CHANGELOG.md).

## Hiện thực v1.1 (đang xây)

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

Chạy thử:

```bash
cp .env.example deploy/.env   # rồi đặt POSTGRES_PASSWORD, MOCK_WEBHOOK_SECRET, JWT_SECRET, TOKEN_KEY
python -c "import secrets;print(secrets.token_urlsafe(48))"                                 # giá trị cho JWT_SECRET
python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"    # giá trị cho TOKEN_KEY

docker compose -f deploy/docker-compose.yml up -d --build   # api :8000, mock platform :9000
curl localhost:8000/health
# giao diện shop giả (chỉ dùng trên máy, /_admin chưa có xác thực): http://localhost:9000  (thêm ?view=testing để hiện nút kiểm thử)

pip install -e ".[dev]"
pytest   # cần Postgres chạy (docker compose up -d postgres)
```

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

## Deliverables

### Architecture
| File | Mô tả |
|------|-------|
| `docs/adr/` | 12 ADR dạng Markdown (001 đến 005 của v1.0, 006 đến 010 đề xuất v1.1, 011 v1.2, 012 v1.2.1) |
| `deliverables/ADRs.docx` | Bản Word của các ADR |
| `deliverables/C4Model.docx` | C4 Level 1 đến 3, Level 4 cho extension interfaces |
| `deliverables/Bounded Context Map.docx` | Context map giữa 6 Bounded Context |
| `deliverables/APISpec.docx`, `specs/APISpecs.md` | 18 endpoints, 18 error codes, thay đổi v1.1 |
| `deliverables/RiskAnalysis.docx` | 13 rủi ro, Risk Matrix, rủi ro mới v1.1 |
| `deliverables/ProtocolComparison.docx` | So sánh MCP, OpenAPI, GraphQL |

### Business Analysis
| File | Mô tả |
|------|-------|
| `deliverables/CungCoNenTang.docx` | Nghiên cứu nền tảng: thị trường, khách hàng, BMC |
| `deliverables/Vision + Stake Analysis + Cap Map.docx` | Vision, stakeholder, Capability Map |
| `deliverables/BizArch.docx` | Value Stream, quy trình, Business Objects, 25 Business Rules |
| `deliverables/ObjChain_KPI.docx` | Objective Chain và 16 KPI |
| `deliverables/PeopleSystemModel.docx` | 9 Use Cases, Roles/Permissions, State Tables, Decision Tables |
| `deliverables/ProjectCharter.docx` | Project Charter |

### Data
| File | Mô tả |
|------|-------|
| `deliverables/DataModels.docx` | ERD, Data Dictionary (17 tables), Relationships |
| `deliverables/Domain Events.xlsx` | 41 domain events (sheet v1.1: 6 event đề xuất) |
| `deliverables/TraceabilityMatrix.xlsx` | UC → Service → Component → API → BR (sheet v1.1: ADR-006 đến 010) |
| `deliverables/ReportTable.docx` | 20 report |
| `deliverables/TechStack.xlsx` | Stack, design patterns, phương pháp |

### Reference
| File | Mô tả |
|------|-------|
| `deliverables/DA2_23520706_PhamPhuKhang.pdf`, `.docx` | Báo cáo đồ án đầy đủ, đã sửa theo đính chính v1.0 và có mục 5.6 đề xuất v1.1 |
| `docs/UCP_Glossary.md` | Thuật ngữ |
| `docs/UCP_v1.1_Addendum.md`, `deliverables/UCP_v1.1_Addendum.docx` | Đính chính và đề xuất v1.1 |
| `diagrams/` | Toàn bộ diagram (BizArch, C4, Data, People & Systems) |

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

*Đồ Án 2 — UIT — 2026*
