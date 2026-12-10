# ADR-011: Hỗ trợ đợt bán giới hạn (drop): trạng thái đợt bán và theo dõi

| Field | Value |
|-------|-------|
| **Status** | Accepted (v1.2, 10/12/2026) |
| **Date** | 02/12/2026 |
| **Author** | Phạm Phú Khang (23520706) |

## Context

- Một số sàn bán theo **đợt giới hạn** (drop): có giờ mở cố định, số lượng ít, không bổ sung hàng, thường mỗi người chỉ mua được vài món. Ví dụ STATIX, sàn thứ hai của UCP: "Drop 001", đợt hàng đánh số, mở lúc 20:00 ngày 20/12/2026 (giờ GMT+7), 4 sản phẩm, không restock. STATIX đã có `GET /api/drops/{number}` trả dữ liệu có cấu trúc: trạng thái (`scheduled`, `early_access`, `public`, `sold_out`, `closed`), giờ mở sớm, giờ mở công khai, giờ của máy chủ STATIX (`serverNow`) và số hàng còn lại. Riêng `/api/shop/products` chỉ nói điều đó trong mô tả sản phẩm, và sản phẩm không mang số đợt.
- UCP chưa biểu diễn được "chưa mở bán". README đã ghi nhận lỗi: đợt chưa mở vẫn báo `in_stock`, vì chỉ có mô tả sản phẩm nói ra điều này. Agent đọc `in_stock` sẽ tưởng mua được ngay.
- Muốn biết lúc nào đợt bán mở, Agent chỉ còn cách gọi `search_products` lặp đi lặp lại. Cách này tốn lượt gọi, đè lên sàn đúng lúc sàn đông nhất, và Agent vẫn có thể bỏ lỡ.
- Ràng buộc từ các ADR đang có: sàn là nguồn sự thật về tồn kho và giá (ADR-006, quy tắc cứng 1); Agent không bao giờ tự xác nhận mua (ADR-007, quy tắc cứng 2); sự kiện đi qua outbox (ADR-010, quy tắc cứng 9).

## Options Considered

### Option A: Không hỗ trợ riêng

Agent tự gọi lặp để theo dõi. **Cons:** trạng thái "chưa mở" vẫn sai, tải đè lên sàn, Agent có thể bỏ lỡ.

### Option B: Chỉ thêm trạng thái đợt bán vào catalog

Sản phẩm trả thêm `drop` (trạng thái, giờ mở, giờ đóng, giới hạn mỗi người). **Pros:** nhỏ, sửa ngay lỗi `in_stock`. **Cons:** Agent vẫn phải tự hỏi lại để biết khi nào mở.

### Option C: Trạng thái đợt bán và `watch_drop` (chọn)

Như B, thêm intent `watch_drop` để UCP theo dõi giúp và báo cho Agent khi đợt bán mở hoặc hết. **Pros:** không ai phải gọi lặp, dùng lại worker và event đã có. **Cons:** thêm một bảng, một worker, hai intent, bốn loại event.

### Option D: Tự động mua khi mở, hoặc xếp hàng thay người dùng

**Từ chối.** Trái quy tắc cứng 2 (người dùng phải đồng ý trên trang xác nhận). Cũng biến UCP thành công cụ giành hàng, điều các sàn drop chống lại, và làm sàn có lý do chặn UCP.

## Decision

**Chọn Option C.** Không thêm phương thức nào vào `PlatformAdapter` (vẫn 13 phương thức) và không thêm mã lỗi (vẫn 23).

### 1. Trạng thái đợt bán ở catalog

- `capabilities()` thêm `drops: true`.
- `getProduct` của sàn có drop trả thêm `drop`:

| Trường | Ý nghĩa |
|---|---|
| `state` | `upcoming`, `early_access`, `open`, `sold_out`, `closed` (STATIX: `scheduled`, `early_access`, `public`, `sold_out`, `closed`) |
| `early_access_at`, `opens_at`, `closes_at` | Thời điểm UTC, có thể `null`. `early_access_at` chỉ có ở sàn có giai đoạn mở sớm |
| `requires` | Điều người mua cần, ví dụ `verified_email`, `verified_phone`, `invite` (mở sớm). Chỉ để hiển thị, sàn vẫn là bên quyết định |
| `limit_per_user` | Số tối đa mỗi người, `null` nếu không giới hạn |
| `number` | Số thứ tự đợt, ví dụ `"001"` (tùy chọn) |

- `availability_type` thêm giá trị `upcoming`, dùng cho cả `upcoming` và `early_access` (người dùng bình thường chưa mua được; người được mời vẫn mua được, UCP chỉ báo giờ mở sớm). `open` dùng `in_stock` hoặc `partial` như cũ, `sold_out` ứng với `out_of_stock`. `pre_order` giữ nghĩa cũ (đặt được ngay, giao sau).
- **UCP không tự tính trạng thái từ đồng hồ của mình.** `state` luôn là giá trị sàn trả về (quy tắc cứng 1). `opens_at` chỉ để hiển thị. Nhờ vậy lệch đồng hồ giữa UCP và sàn không làm UCP báo mở sai.
- `drop` chỉ có ở sản phẩm của sàn drop. Trường là bổ sung, sàn thường không bị ảnh hưởng.

### 2. Intent `watch_drop` và `unwatch_drop`

- `POST /v1/intent` với `method: watch_drop`, `params: {platform_id, product_id}`. Bắt buộc `Idempotency-Key` (quy tắc cứng 4). `unwatch_drop` cùng tham số.
- Chỉ nhận sản phẩm có `drop` với `state` là `upcoming`, `early_access` hoặc `open` (`early_access` thêm khi làm: người chưa được mời vẫn cần biết lúc mở công khai). Sản phẩm không phải drop hoặc đã `sold_out` / `closed`: `UCP_BAD_REQUEST`.
- Mỗi Agent tối đa **20** theo dõi cùng lúc, vượt thì `UCP_QUOTA_EXCEEDED`.
- **Không cần UserLink**, chỉ cần `read_catalog` (Khang quyết định 10/12/2026). Trạng thái đợt bán là thông tin công khai, theo dõi thuộc về Agent chứ không thuộc về người dùng, và việc mua vẫn cần liên kết và trang xác nhận như cũ. Agent có thể hứa báo tin trước khi người dùng có tài khoản trên sàn. Theo dõi còn đến khi `unwatch_drop` hoặc đợt bán kết thúc; gỡ liên kết không ảnh hưởng.
- Bảng `catalog.drop_watches` (agent, nền tảng, sản phẩm, trạng thái đã biết, lần kiểm tra cuối). Mỗi Agent chỉ có một theo dõi cho một sản phẩm.

### 3. DropWatcher (worker)

- Chạy cùng vòng worker hiện có, nhận hàng bằng `FOR UPDATE SKIP LOCKED`, commit trước khi gọi sàn (như `OrderSyncWorker`).
- Gọi `getProduct`, so `drop.state` với trạng thái đã biết, và khi đổi thì ghi event qua outbox trong cùng giao dịch (quy tắc cứng 9).
- Tần suất kiểm tra theo khoảng cách tới giờ mở: xa thì thưa (mỗi 5 phút), trong 10 phút trước `opens_at` thì mỗi 15 giây, đã mở thì mỗi 30 giây cho đến khi hết hàng. Không bao giờ nhanh hơn 15 giây, để UCP không đè lên sàn lúc đông nhất.
- Quyết định theo **trạng thái**, không theo giờ. Nếu sàn hoặc UCP sập đúng lúc mở, khi chạy lại worker thấy `open` và vẫn báo (có thể trễ, không bỏ lỡ).
- Theo dõi tự xóa khi `sold_out` hoặc `closed` (sau khi đã báo).

### 4. Event

Thêm vào log theo Agent, đi qua SSE và `/events?after=` như các event khác. Payload chỉ có id và trạng thái.

`GET /events` và luồng SSE hiện cần `view_order` (tức là cần UserLink). Để Agent không có liên kết vẫn nhận được tin, hai đường này chỉ cần `read_catalog`: Agent không có `view_order` chỉ nhận event `Drop*`, Agent có `view_order` nhận mọi event như hiện nay. Nhờ vậy gỡ liên kết vẫn chặn Agent đọc event đơn hàng của người dùng.


| Event | Khi nào |
|---|---|
| `DropOpened` | sang `early_access` hoặc `open` (payload có `state`; ở `early_access` chỉ người được mời mua được) |
| `DropSoldOut` | `open` sang `sold_out` |
| `DropClosed` | sang `closed` khi chưa hết hàng |
| `DropRescheduled` | `opens_at` đổi khi vẫn `upcoming` |

Mỗi (theo dõi, trạng thái) chỉ báo một lần. Consumer chống trùng theo event ID như cũ.

### 5. MCP server

Thêm tool `watch_drop` và `unwatch_drop` (từ 14 lên 16 tool). Hướng dẫn cho Agent:
- Sản phẩm `upcoming`: nói rõ giờ mở, đề nghị theo dõi, không hứa là mua được.
- Không gọi `search_products` lặp để chờ. Dùng `watch_drop` rồi chờ event.
- Khi có `DropOpened`: báo người dùng. Chỉ `create_checkout` nếu người dùng muốn. Mua vẫn qua trang xác nhận như thường.

### 6. Việc ở các bên khác

- **Sàn giả:** thêm chế độ drop (sản phẩm có `opens_at`, `closes_at`, `limit_per_user`). Dùng `/_admin/clock` có sẵn để test chuyển trạng thái mà không phải chờ.
- **STATIX:** đã có `/api/drops/{number}` với `serverNow`, nên UCP dùng đồng hồ của sàn, không cần đồng hồ riêng. Còn thiếu một việc nhỏ ở repo STATIX: sản phẩm trong `/api/shop` chưa cho biết thuộc đợt nào, nên cần thêm `drop_number`. Đề xuất: STATIX thêm trường này, adapter gọi `/api/drops/{number}`.
- **Adapter STATIX:** chuyển `drop` sang dạng chung. Liên kết tài khoản, checkout và đơn hàng của STATIX vẫn là việc riêng, chưa làm. Phần theo dõi không phụ thuộc vào chúng, nhưng chưa mua được trong đợt thì theo dõi chỉ để báo tin.

### Ngoài phạm vi

Tự động mua khi mở, hàng đợi hoặc phòng chờ (`UCP_QUEUED`), vượt CAPTCHA, giành hàng bằng nhiều Agent, theo dõi hàng bổ sung (STATIX không restock), theo dõi nhiều sản phẩm trong một lệnh.

## Consequences

- **Tích cực:** sửa lỗi `in_stock` cho đợt chưa mở. Agent biết đúng khi nào mua được mà không gọi lặp. Quy tắc cứng 1, 2 và 9 giữ nguyên, hợp đồng adapter và bảng mã lỗi không đổi.
- **Tiêu cực:** thêm một bảng, một worker, hai intent (7 lên 9), bốn loại event, hai tool MCP. `/events` và SSE đổi quyền từ `view_order` sang `read_catalog` (có lọc theo loại event). Cần sửa `specs/openapi.yaml`, `specs/APISpecs.md` và `AGENTS.md` mục 8 khi được duyệt. Cần việc ở STATIX trước khi có dữ liệu thật.
- **Rủi ro còn lại:** người dùng vẫn có thể thua người mua nhanh hơn bằng tay. UCP không giải quyết việc đó và không nên. Polling vẫn tạo tải lên sàn: chặn bằng nhịp tối thiểu 15 giây và giới hạn 20 theo dõi mỗi Agent.
- **Cần Khang quyết định trước khi làm:**
  1. ~~Thêm giá trị `upcoming` vào `availability_type`?~~ Đã quyết (10/12/2026): có.
  2. ~~Theo dõi có bắt buộc UserLink không?~~ Đã quyết (10/12/2026): không, chỉ cần `read_catalog`; `/events` lọc theo quyền (mục 2 và 4).
  3. ~~Nhịp kiểm tra và giới hạn theo dõi?~~ Đã quyết (10/12/2026): dùng 5 phút, 15 giây, 30 giây và 20 theo dõi mỗi Agent làm giá trị khởi điểm, để trong cấu hình, đo lại sau khi chạy thử.
- **Liên quan:** ADR-006, ADR-007, ADR-009, ADR-010; README (STATIX, lỗi `in_stock`); quy tắc BR-26 (giới hạn checkout đang mở) không đổi.
