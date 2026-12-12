# Changelog

## 2026-12-13: từ chối secret webhook mẫu

- UCP không khởi động nếu `MOCK_WEBHOOK_SECRET` để trống hoặc là `change-me` (giá trị trong `.env.example`). Trước đây `change-me` được chấp nhận, nên ai cũng ký giả được webhook "đã thanh toán" của sàn giả. Không đặt biến này (chạy dev) thì vẫn như cũ.

## 2026-12-11: v1.2 phần C, ba lỗ hổng độ tin cậy

- **Outbox dead-letter:** event liên tục thất bại không còn chặn hàng đợi mãi mãi. Sau 10 lần thất bại kéo dài ít nhất 5 phút, relay đặt event sang một bên (`dead_at`, log ERROR) và các event phía sau đi tiếp; các event đó đến Agent mà không có event bị đặt sang bên. `python -m ucp.tools.outbox dead|retry` để xem và xếp lại. Thêm cột `first_failed_at`, `dead_at` cho `trade.outbox` và `catalog.outbox`.
- **Sàn trả 401 cho token UCP tưởng còn hạn** (bị thu hồi sớm, lệch đồng hồ): adapter hỏi identity một lần, identity làm mới token chỉ khi token đang lưu vẫn là token bị từ chối (hai request cùng lúc không làm mới hai lần), rồi lệnh gọi được lặp lại một lần với cùng Idempotency-Key. Lần 401 thứ hai là `UCP_LINK_EXPIRED` sau đúng một lần làm mới; refresh token hết hạn vẫn làm link `expired`. Trước đây link vẫn `active` và mọi lệnh gọi trả `UCP_LINK_EXPIRED` cho đến khi token tự hết hạn.
- **Đơn bị sàn từ chối khi đặt hoặc đối soát:** dòng đơn vẫn bị xóa (checkout giữ `failure_code`, event `CheckoutCancelled` vẫn gửi), nhưng bảng mới `trade.order_refusals` ghi order id, khóa, mã lỗi và lời của sàn, kèm log WARNING. Worker không còn log "still reconciling" cho đơn bị từ chối. Agent vẫn chỉ thấy mã lỗi và câu chung; `GET /orders/{id}` của đơn đó vẫn 404. Trạng thái `refused` hoặc 410 kèm lý do sẽ đổi bảng trạng thái và API, cần Khang duyệt.
- Không đổi UCP API, mã lỗi hay hợp đồng.

## 2026-12-11: v1.2 phần C, giới hạn tốc độ và quota bằng Redis

- Gateway giới hạn theo từng Agent, đếm trong Redis (dùng chung cho mọi instance UCP). Mọi lời gọi đã xác thực tính vào cửa sổ một phút: quá 60 lần mỗi phút (`RATE_LIMIT_PER_MINUTE`) thì 429 `UCP_RATE_LIMITED`. Cửa sổ cố định, nên một đợt dồn qua ranh giới phút có thể lên tới gấp đôi giới hạn.
- Mỗi `POST /v1/intent` còn tính vào cửa sổ theo ngày UTC: quá 1000 mỗi ngày (`DAILY_INTENT_QUOTA`, giá trị khởi đầu cho gói miễn phí) thì 429 `UCP_QUOTA_EXCEEDED`. Số đếm gồm cả lần phát lại idempotent và intent lỗi.
- Hai lỗi 429 có header `Retry-After` và `details.retry_after` (giây đến cửa sổ kế tiếp).
- Redis ngừng: lời gọi đọc (mọi thứ trừ `POST /v1/intent`) dùng bộ đếm trong từng tiến trình (cùng giới hạn, tính riêng mỗi tiến trình); `POST /v1/intent` bị từ chối 503 `UCP_PLATFORM_UNAVAILABLE` (`details.retry_after` 5), vì ghi mà không có số đếm chung thì không được cho qua (addendum R-14, AGENTS.md mục 9). Sau một lỗi, UCP không hỏi Redis trong 5 giây để request không phải chờ timeout.
- Thêm thư viện `redis`. Từ nay chạy UCP và test đều cần Redis (compose đã có; CI thêm service Redis; test dùng Redis db 15 và xóa sạch db này).
- Không thêm mã lỗi hay endpoint; chỉ thêm header `Retry-After`. Hai con số 60 và 1000 là đề xuất, spec chỉ nói 60 req/min.

## 2026-12-11: v1.2 phần C, tìm kiếm nhiều sàn (`partial`)

- `GET /v1/products` nhận `platform_id` là một sàn hoặc tối đa 5 sàn cách nhau bằng dấu phẩy (ví dụ `mock,statix,medusa`); trùng thì bỏ bớt. Các sàn được hỏi song song, kết quả gộp, mỗi sản phẩm mang `platform_id` riêng.
- `partial: true` khi ít nhất một sàn trong danh sách không trả lời (quá thời gian, circuit breaker mở, sàn tắt). Không sàn nào trả lời: 503 `UCP_PLATFORM_UNAVAILABLE`; sàn không tồn tại: 404 `UCP_NOT_FOUND`; danh sách rỗng hoặc quá 5: 400 `UCP_BAD_REQUEST`.
- Chi tiết, giá và tồn kho vẫn chỉ một sàn. Không thêm mã lỗi, API chỉ thêm, một sàn chạy như trước.
- Thay đổi hợp đồng đã được Khang duyệt ngày 2026-12-11 (ADR-009 đã ghi tìm kiếm nhiều sàn trả `partial`).
- Tool MCP `search_products` ghi rõ cách dùng danh sách sàn và `partial`. Cập nhật `specs/openapi.yaml` và `specs/APISpecs.md`.

## 2026-12-11: v1.2.1, honeytoken khóa API (ADR-012)

- Khóa API mồi lưu dạng hash trong `identity.honeytokens`; trúng mồi trả y như khóa sai và ghi cảnh báo sau khi đã trả lời.
- `identity.honeytoken_hits` đếm theo địa chỉ kết nối (không đọc X-Forwarded-For); log WARNING tối đa một dòng mỗi 10 phút cho mỗi cặp (mồi, địa chỉ), không bao giờ ghi khóa.
- Công cụ `python -m ucp.tools.honeytoken new|hits`.
- Chỉ đặt khóa mồi khi triển khai (bước 11). Không đổi UCP API, mã lỗi hay hợp đồng.

## 2026-12-11: Medusa: sàn thứ ba, duyệt, liên kết, mua, hủy và webhook (4a đến 4c)

- Sàn thứ ba `medusa`, shop Medusa tự dựng (dự án riêng, cổng 9100), nối qua `ucp/adapters/medusa/`: tìm kiếm, liên kết tài khoản, checkout, đặt đơn, tra đơn theo khóa idempotency.
- Không giữ hàng: đề xuất ghi "không đảm bảo tồn kho", `create_checkout` có thể trả `UCP_INSUFFICIENT_STOCK`. Địa chỉ giao là địa chỉ mặc định của khách trong Medusa; chưa có thì shop từ chối (`UCP_FORBIDDEN`). Thanh toán là giả.
- Hủy đơn: chưa trả tiền thì hủy ngay (`only_if_unpaid`); đã trả thì cần user đồng ý trên trang xác nhận, có hoàn tiền.
- Webhook có chữ ký (header `x-medusa-`, khóa `MEDUSA_WEBHOOK_SECRET`) báo đã trả, thất bại, đã hủy; trống thì từ chối và UCP tự hỏi lại trong khoảng 30 giây.
- Hướng dẫn MCP, README và `.env.example` cập nhật. Không đổi UCP API hay hợp đồng.

## 2026-12-10: v1.2 phần A, theo dõi đợt bán (ADR-011)

- Catalog: sản phẩm bán theo đợt có trường `drop`; `availability_type` thêm `upcoming`.
- Intent mới `watch_drop`, `unwatch_drop` (chỉ cần `read_catalog`); 2 tool MCP tương ứng (16 tool).
- DropWatcher: hỏi sàn một lần cho mỗi sản phẩm dù nhiều Agent theo dõi; 4 event `Drop*` qua `catalog.outbox`.
- `/events` và `/events/stream` không còn đòi UserLink: Agent chưa liên kết chỉ nhận event `Drop*`; hủy liên kết thì event đơn hàng ngừng ngay.
- Sàn giả có chế độ drop (`POST /_admin/products/{id}/drop`). STATIX chưa gửi dữ liệu `drop` qua `/api/shop`, nên với STATIX tính năng này chưa chạy.

## 2026-12-03: STATIX, hướng dẫn MCP và README (lát E)

- Hướng dẫn của MCP server nói rõ có thể mua ở `statix` (thanh toán giả), khi nào bị từ chối và user phải làm gì trên website STATIX.
- README: bảng STATIX cập nhật theo các lát A đến D; cách đặt `STATIX_CLIENT_SECRET` và `STATIX_WEBHOOK_SECRET`.
- Không đổi UCP API hay hợp đồng.

## 2026-12-03: STATIX hủy đơn (lát D)

- `cancel_order` của `statix` chạy qua adapter kế thừa: chưa trả tiền thì STATIX hủy ngay và mở bán lại số (`only_if_unpaid`), đã trả tiền thì chỉ hủy sau khi user đồng ý trên trang xác nhận (STATIX trả `ORDER_PAID`, UCP đổi thành `UCP_CONFIRMATION_REQUIRED`), số bị loại và ghi hoàn tiền (`refund_ref`).
- Bỏ phần "chưa hỗ trợ" còn lại của `StatixAdapter`. Không đổi UCP API hay hợp đồng.

## 2026-12-03: STATIX đặt đơn và thanh toán (lát C)

- `place_order`, `get_order` và tra đơn theo khóa idempotency của `statix` chạy qua adapter kế thừa từ sàn giả. Hủy đơn vẫn chưa có (lát D).
- Webhook: `receive_event` lấy tiền tố header và khóa bí mật theo từng sàn. STATIX ký bằng `X-Statix-Event-Id`, `X-Statix-Timestamp`, `X-Statix-Signature` và khóa `STATIX_WEBHOOK_SECRET` (trống thì từ chối, `UCP_NOT_FOUND`). Cùng công thức `sha256=HMAC(secret, ts + "." + body)` như sàn giả.
- Circuit breaker cho mỗi sàn (`ucp/adapters/breaker.py`): sau 5 lần lỗi liên tiếp (không kết nối được, timeout, 5xx) thì từ chối ngay trong 15 giây rồi cho thử lại một lần. Lỗi 4xx không tính. Khi từ chối ngay, yêu cầu chưa rời UCP nên an toàn để thử lại (khác `PlatformTimeout`, luật cứng 5). Đã bỏ ghi chú "no circuit breaker yet" trong `mock/client.py`.
- Không đổi UCP API hay hợp đồng.

## 2026-12-03: STATIX giữ chỗ (lát B)

- `StatixAdapter` nay kế thừa `MockPlatformAdapter`: STATIX sao chép đường dẫn, dạng dữ liệu và định dạng lỗi của sàn giả, nên adapter chỉ đổi địa chỉ (`STATIX_BASE_URL/api/shop`), kết nối và timeout riêng, cùng vài mã lỗi thêm: `CAP_REACHED` thành `UCP_MAX_PER_USER`, `NOT_OPEN` thành `UCP_PRODUCT_UNAVAILABLE`, `NOT_ELIGIBLE` thành `UCP_FORBIDDEN` (kèm lời STATIX nói user phải làm gì trên website).
- Báo giá, phí giao hàng, tạo giỏ (giữ chỗ), gia hạn và nhả giữ chỗ chạy được với `statix`. Đặt đơn, xem đơn và hủy đơn của `statix` vẫn trả `UCP_BAD_REQUEST` (lát C và D).
- Không đổi UCP API hay hợp đồng.

## 2026-12-03: Liên kết tài khoản STATIX (lát A)

- Bảng đăng nhập theo từng sàn (`platform_auth` trong `ucp/common/config.py`): `auth_base`, `api_base`, `client_id`, `confirm_client_id`, `client_secret`. Sàn `mock` giữ giá trị cũ; `statix` dùng `STATIX_BASE_URL`, `STATIX_CLIENT_ID`, `STATIX_CONFIRM_CLIENT_ID` và `STATIX_CLIENT_SECRET`.
- `start_link`, `platform_login`, `_refresh`, `_login_url` và `confirm_login` đọc bảng này theo sàn của liên kết hoặc của đơn. Bỏ kiểm tra "chỉ liên kết được với mock" (PR #14). Chưa đặt `STATIX_CLIENT_SECRET` thì liên kết STATIX vẫn trả `UCP_BAD_REQUEST`.
- `platform_login` nhận thêm `platform_id` (bắt buộc) và `confirm` thay cho `client_id`.
- Chưa làm: giữ chỗ, đặt hàng, hủy và webhook của STATIX (các lát B đến E). Không đổi UCP API hay hợp đồng.

## 2026-12-02: Sàn STATIX (chỉ xem hàng)

- Thêm `platform_id="statix"`: tìm kiếm và xem chi tiết sản phẩm qua adapter mới, cấu hình `STATIX_BASE_URL`. Adapter này có kết nối và timeout riêng (ADR-009).
- Liên kết tài khoản chỉ có ở sàn `mock`: sàn khác trả `UCP_BAD_REQUEST`. Giỏ hàng, đơn hàng và phí giao hàng của `statix` cũng trả `UCP_BAD_REQUEST`.
- Khang đồng ý dùng STATIX làm adapter thật thứ hai, thay cho WooCommerce ghi ở `AGENTS.md` mục 6.
- Đã biết, chưa làm: drop chưa mở vẫn báo `in_stock` (`AvailabilityType` không có giá trị "chưa mở bán", `pre_order` mang nghĩa khác), chỉ mô tả sản phẩm cho biết; chưa có circuit breaker cho adapter.
- Không đổi UCP API hay hợp đồng.

## 2026-11-25: Bấm đồng ý là thực hiện luôn

### Đổi ADR và luồng (Khang quyết định)
- ADR-007 sửa đổi: bấm đồng ý trên trang xác nhận thì UCP đặt đơn (rồi chuyển sang trang thanh toán) hoặc hủy đơn ngay. `confirm_order` và `cancel_order` của Agent trả lại kết quả đó.
- Sau khi sàn từ chối hủy, `cancel_order` trả `UCP_CANNOT_CANCEL` thay vì đòi xác nhận lại.
- Cập nhật addendum C3, `specs/APISpecs.md`, `specs/openapi.yaml`.

## 2026-11-25: Claude tự chờ user xác nhận

- Tool MCP `confirm_order` và `cancel_order` có `wait_for_user`, `get_order` có `wait_for_payment`: lời gọi được giữ tối đa 50 giây và hoàn tất ngay khi user đồng ý hoặc trả tiền, nên user không phải báo lại cho Agent (BR-23). UCP vẫn kiểm tra xác nhận ở mỗi lần gọi.
- Không đổi UCP API.

## 2026-11-25: Link đơn đã hủy

- `cancel_order` trả thêm `order_url`, trang đơn hàng của sàn. Tool MCP yêu cầu Claude đưa link này cho user sau mỗi lần hủy.
- Shop giả có trang `GET /order/{id}`: trạng thái, món hàng và tiền hoàn.

## 2026-11-25: Trang xác nhận ít bước hơn

- Trình duyệt đã đăng nhập sàn thì link xác nhận mua và hủy đi thẳng tới trang của UCP, không cần bấm Continue. User vẫn phải bấm đồng ý trên trang đó (ADR-007 không đổi).
- UCP dùng client OAuth riêng `ucp-confirm` cho việc này. Liên kết tài khoản vẫn dùng `ucp` và vẫn phải bấm Continue; code cấp cho `ucp-confirm` không dùng để liên kết được.
- Link xác nhận và link thanh toán dính dấu ngoặc ở cuối vẫn chạy.
- API ghi log lý do khi từ chối một request (không ghi query string).

## 2026-11-25: Hủy đơn chưa thanh toán không cần xác nhận

### Đổi ADR và hợp đồng (Khang quyết định)
- ADR-007 sửa đổi: `cancel_order` trên đơn chưa thanh toán hủy ngay, trả `confirmed_by_user: false`, và sàn báo cho user. Đơn đã hoặc đang thanh toán vẫn cần trang xác nhận.
- `PlatformAdapter.cancelOrder` nhận `onlyIfUnpaid`; sàn kiểm tra và hủy trong cùng một bước để không hủy nhầm đơn vừa trả tiền.
- Shop giả: lưu thông báo cho user, hiện ở "My orders" và số đếm trên tab.
- Cập nhật `specs/openapi.yaml`, `specs/APISpecs.md`, addendum (C2, C6). Mô tả tool MCP cập nhật theo.

## 2026-11-25: Shop giả nhớ đăng nhập

- `mock_platform`: sau khi đăng nhập, trình duyệt được nhớ 1 giờ bằng cookie (HttpOnly, SameSite=Lax). Trang xác nhận hiện "Continue as <user>" thay vì hỏi lại mật khẩu, có nút đổi tài khoản. Nút Continue cần token chống CSRF, trang không cho nhúng khung. "My orders" dùng `GET/POST/DELETE /shop/session` thay cho `POST /shop/my-orders`, không còn giữ mật khẩu trong trang.
- Không đổi UCP hay hợp đồng API. User vẫn phải bấm đồng ý trên trang xác nhận của UCP cho mỗi lần mua và hủy.

## 2026-11-25: Bước 10, MCP server

### Thêm
- `mcp_server/`: một tool cho mỗi intent (7) và 7 tool đọc, gọi UCP API qua HTTP. Dùng MCP Python SDK chính thức 2.x (spec 2026-07-28), phụ thuộc tùy chọn `[mcp]`.
- Chạy stdio (cục bộ) hoặc Streamable HTTP. HTTP luôn yêu cầu OAuth: một mật khẩu chủ, PKCE, đăng ký client động chỉ cho callback của Claude hoặc ứng dụng trên chính máy người dùng.
- Mỗi tool intent nhận `idempotency_key` để gửi lại an toàn (quy tắc cứng 4 và 5). Khóa API và token không xuất hiện trong kết quả tool (quy tắc cứng 13).

Không đổi ADR, hợp đồng API hay quy tắc cứng.

## 2026-11-25: Bước 9, hủy đơn và các intent còn lại

### Đổi hợp đồng (đã được duyệt)
- `cancel_order`: lỗi `UCP_CONFIRMATION_REQUIRED` mang `details.confirm_url`. Trang `/confirm/{id}` dùng chung cho checkout và yêu cầu hủy; token xác nhận mua không dùng để xác nhận hủy được (ADR-007).
- `PlatformAdapter`: `createCheckout` và `getQuote` nhận hình thức giao và mã giảm giá; thêm `shippingOptions(region)` (method thứ 13) cho `GET /shipping/options`. Phí và giảm giá luôn do sàn tính (ADR-006).
- Proposal có thêm `shipping_method_id`.
- ADR-006 và addendum (mục C2 và phần đánh đổi) cập nhật thành 13 method.
- BR-26 trả `UCP_QUOTA_EXCEEDED`: 3 checkout đang mở mỗi user mỗi sàn, chờ 10 phút sau 3 lần hết hạn liên tiếp (cấu hình được).
- Hoàn tiền: chỉ lưu và trả `refund_ref`, chưa theo dõi trạng thái.

### Sửa
- Sàn từ chối một đơn đang đối soát: checkout ghi lại mã lỗi và phát `CheckoutCancelled`, gọi lại `confirm_order` nhận đúng lý do thay vì `UCP_CONFIRMATION_REQUIRED`.

## 2026-11-25: Bước 8, notification (hợp đồng API cho event)

### Đổi hợp đồng API (đã được duyệt)
- `specs/openapi.yaml`, `specs/APISpecs.md`: `GET /events/stream` nhận `Last-Event-ID`, gửi `id:` và `retry:`, và tự đóng khi hết thời hạn hoặc Agent mất quyền. Cả `/events` và `/events/stream` có thêm lỗi 400 và 403 (cần UserLink). Payload đổi trạng thái đơn dùng `status` và `previous`.

### Khác thiết kế
- Thay cho fanout queue theo từng instance (addendum C5, B13), mỗi stream đọc log của Notification mỗi giây. Nhiều instance vẫn nhận đủ event mà chưa cần broker. Đổi sang LISTEN/NOTIFY hoặc fanout qua broker khi việc đọc lặp trở nên tốn kém. Không đổi ADR hay quy tắc cứng.

## 2026-11-25: Bỏ khóa bí mật mặc định công khai (rà soát bảo mật 2026-11-24)

### Sửa
- `ucp.common.config`: `jwt_secret` và `token_key` không còn giá trị mặc định ghi trong repo. Không đặt thì mỗi tiến trình tự sinh khóa ngẫu nhiên (chỉ dùng khi dev). Giá trị rỗng, `change-me` hoặc giá trị mặc định cũ bị từ chối khi khởi động, và lỗi không in lại giá trị (quy tắc cứng 13). Trước đây ai cũng ký được token xác nhận của người dùng (vi phạm ADR-007, quy tắc cứng 2) và giải mã được token sàn đã lưu (quy tắc cứng 12).
- `deploy/docker-compose.yml`: service `api` bắt buộc có `JWT_SECRET` và `TOKEN_KEY` trong `.env`.
- `identity`: token có claim `purpose` (token trang xác nhận) không dùng làm phiên agent được. Token sàn không giải mã được (đổi `TOKEN_KEY`) trả `UCP_LINK_EXPIRED` thay vì lỗi 500, và liên kết không bị đánh dấu hết hạn.
- `trade`: gửi xác nhận không khớp checkout (đề xuất đã đổi) trả `UCP_FORBIDDEN` thay vì báo "Confirmed" mà không ghi gì. Gửi lại cùng một xác nhận vẫn trả 200.

Không đổi ADR, hợp đồng API hay quy tắc cứng.

## 2026-11-22: Sửa lỗi sàn giả và cấu hình compose sau rà soát

### Sửa
- `mock_platform`: gộp các dòng cùng `variant_id` trước khi kiểm tra tồn kho. Trước đây hai dòng cùng biến thể (mỗi dòng 1, tồn kho 1) đều qua kiểm tra nên bán quá số lượng.
- `mock_platform`: gọi lại `placeOrder` với cùng idempotency key giờ kiểm tra chủ đơn, người dùng khác nhận 404.
- `mock_platform`: `/oauth/token` trả 400 khi body JSON sai hoặc không phải object (trước đây 500).
- `mock_platform`: `/_admin/config` không còn trả `webhook_secret` (quy tắc cứng 13).
- `deploy/docker-compose.yml`: Postgres, Redis và sàn giả chỉ bind `127.0.0.1`. `POSTGRES_PASSWORD` và `MOCK_WEBHOOK_SECRET` bắt buộc đặt trong `.env`, không còn giá trị mặc định. Thêm healthcheck cho `api` và `mock-platform`.
- `ucp.common.config.get_settings()` có cache.

Lưu ý: compose đọc `.env` ở thư mục `deploy/`, còn `.env.example` nằm ở thư mục gốc.

## 2026-11-14: Thêm báo cáo đồ án

- `deliverables/DA2_23520706_PhamPhuKhang.pdf`, `.docx`: báo cáo đầy đủ, đã áp dụng đính chính A1 đến A17 và thêm mục 5.6 "Đề xuất thiết kế v1.1 (bổ sung sau bảo vệ)". 9 bảng trong mục 5.6 dùng cùng kiểu bảng với phần còn lại của báo cáo (header nền đen, viền xám, dòng xen kẽ), có chú thích Bảng 5.6.1 đến 5.6.9.

## 2026-11-14: Đính chính và đề xuất v1.1

Thiết kế v1.0 (bản bảo vệ 06/2026) giữ nguyên. Các file Word sửa bằng **Track Changes** (mở trong Word để xem và Accept), các file Excel có **comment** ở ô đã sửa ghi giá trị cũ. Chi tiết lý do ở [`docs/UCP_v1.1_Addendum.md`](docs/UCP_v1.1_Addendum.md).

### Mới
- `docs/UCP_v1.1_Addendum.md`, `deliverables/UCP_v1.1_Addendum.docx`: 19 đính chính, 18 điểm yếu thiết kế, thiết kế v1.1, hướng hiện thực.
- `docs/adr/ADR-006` đến `ADR-010` (Proposed, v1.1).
- `deliverables/ADRs.docx`: bản Word của các ADR (trước đây chỉ có ở máy), thêm ADR-006 đến 010.
- `deliverables/TechStack.xlsx` (trước đây chỉ có ở máy).
- `CHANGELOG.md`.

### Sửa (v1.0, đính chính)

| File | Trước | Sau |
|---|---|---|
| `APISpec.docx` | "20 endpoints (… + 2 internal)" | 18 endpoints, 16 đường dẫn HTTP |
| `APISpec.docx` | T6 `/shipping/options?address=...`, auth `read_catalog` | `?city=...&district=...`, auth JWT (khớp phần chi tiết) |
| `APISpec.docx` | cancel_order: "Release reservation" | Gọi `PlatformAdapter.cancelOrder`, sàn hoàn hàng về kho (reservation đã `converted`) |
| `RiskAnalysis.docx` | "4 CAO, 7 TRUNG BÌNH, 2 THẤP" | 4 CAO, 8 TRUNG BÌNH, 1 THẤP |
| `RiskAnalysis.docx` | Risk Matrix (bảng và hình): R-10, R-11 ở Tác động TB; R-13 ở XS Trung bình; R-12 ở XS Thấp | R-10, R-11 ở (XS Trung bình, Tác động Cao); R-13 ở (XS Cao, TB); R-12 ở (XS Cao, Thấp). Hình được vẽ lại (thay ảnh không hiện trong Track Changes) |
| `ADRs.docx`, `ADR-004.md` | Intent: `…, initiate_payment, link_identity` | Intent: `create_checkout, confirm_order, cancel_order`. Liên kết qua REST, thanh toán bên trong `confirm_order` |
| `Domain Events.xlsx` | Tổng kết Trade & Order: 14 | 13 (tổng 41) |
| `TraceabilityMatrix.xlsx` | Cột BR: UC-01, UC-02, UC-03 thiếu 6 BR so với sheet BR Coverage | Thêm BR-02 (UC-01); BR-11, 12, 21, 24, 25 (UC-02); BR-24, 25 (UC-03) |
| `TechStack.xlsx` | Target: Java 21 + Spring Boot | Python 3.12 + FastAPI (khớp container diagram) |
| `TechStack.xlsx` | "14 containers", "Domain Events (40+)" | 13 containers, Domain Events (41) |
| `specs/APISpecs.md` | Bảng mã lỗi thiếu `UCP_AGENT_SUSPENDED` (17 dòng) | 18 dòng |
| `docs/UCP_Glossary.md` | "14 containers"; scope thiếu `manage_identity` | 13 containers; đủ 5 scope |
| `README.md` | "20 API endpoints"; tên file trong bảng Deliverables không tồn tại (`UCP_C4Model.docx`, `UCP_QuickStart.md`...) | 18 endpoints; bảng liệt kê đúng file có trong repo |

### Thêm (v1.1, đề xuất)
- `APISpec.docx`, `specs/APISpecs.md`: mục v1.1 (intent và endpoint mới, Idempotency-Key, 5 mã lỗi mới).
- `RiskAnalysis.docx`: R-14 (Redis), R-15 (token của sàn), R-16 (phishing trang xác nhận), Risk Matrix v1.1, ghi chú rủi ro v1.0 thay đổi.
- `ADRs.docx`, `ADR-001/002/005.md`: mục "Cập nhật v1.1".
- `Domain Events.xlsx`, `TraceabilityMatrix.xlsx`: sheet "v1.1 (đề xuất)".
- `docs/UCP_Glossary.md`: thuật ngữ v1.1.

### Không sửa
- Ngày các ADR: báo cáo và ADRs.docx lệch nhau, mỗi bên có ngày trước khi dự án bắt đầu (09/03/2026). Không còn bằng chứng về ngày thật, nên chỉ ghi nhận (Addendum A19).
- Báo cáo `DA2_23520706_PhamPhuKhang` (PDF bản bảo vệ): đính chính nằm ở Addendum Phần A.
