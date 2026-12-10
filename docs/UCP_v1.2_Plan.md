# UCP v1.2: kế hoạch (bản nháp)

| | |
|---|---|
| **Trạng thái** | Đã duyệt (10/12/2026). Phần B xong (PR #14 đến #22, 02 và 03/12). Phần A và C chưa làm |
| **Ngày** | 02/12/2026, cập nhật 10/12/2026 |
| **Tác giả** | Phạm Phú Khang (23520706) |

v1.1 xong bước 1 đến 10 (bước 11, deploy, chưa làm). v1.2 là bản kế tiếp, nhắm vào một mốc cụ thể: **STATIX Drop 001 mở lúc 20:00 ngày 20/12/2026 (GMT+7)**, theo trang landing của STATIX. Từ 02/12 còn 18 ngày.

## 1. Mục tiêu

Đến Drop 001, một Agent qua UCP phải làm được với STATIX những gì nó đã làm được với sàn giả:

1. Biết đợt bán đang ở trạng thái nào, khi nào mở, và được báo khi mở.
2. Liên kết tài khoản STATIX của người dùng, tạo checkout, để người dùng xác nhận và trả tiền, theo dõi đơn, hủy đơn.
3. Chịu được lượng gọi tăng vọt quanh giờ mở mà không làm sập sàn hay sàn khác.

## 2. Phạm vi

### Trong phạm vi

| # | Phần | Nội dung |
|---|---|---|
| A | Đợt bán (drop) | [ADR-011](adr/ADR-011-drop-support.md): trạng thái đợt bán trong catalog, `watch_drop` và `unwatch_drop`, 4 event, 2 tool MCP |
| B | Mua qua STATIX | Liên kết tài khoản, báo giá và phí giao hàng, checkout có giữ hàng, đơn hàng, hủy, webhook trong adapter STATIX |
| C | Gia cố | Circuit breaker mỗi adapter, rate limit và quota bằng Redis, tìm kiếm nhiều sàn trả `partial: true` |

### Ngoài phạm vi

- **Giao diện cho sàn giả:** STATIX là website thật có giao diện riêng, đủ cho demo. Sàn giả giữ vai trò đồ giả để test.
- **Deploy lên VPS (bước 11 của v1.1):** đặt sau v1.2 để deploy một lần. Nếu muốn demo công khai trước Drop 001 thì phải làm trước ngày 20/12.
- **Honeypot, thanh toán thật (VNPay, MoMo), trả hàng, adapter sàn khác, tự động mua khi mở, hàng đợi:** ghi nhận, không làm.

## 3. Hiện trạng STATIX

Lấy từ code trong repo STATIX ngày 02/12 (đọc `src/app/api`, `drop-status.ts`, `catalogue.ts`, `holds.ts`, `purchase-rules.ts` và `PROGRESS.md`), không phải từ tài liệu.

| Có sẵn | Ghi chú |
|---|---|
| `GET /api/drops/{number}` | Trạng thái có cấu trúc, `earlyAccessAt`, `publicAt`, `nextAt`, `serverNow`, số hàng còn lại mỗi bản. Trạng thái tính theo đồng hồ máy chủ STATIX |
| `GET /api/shop/products`, `/products/{id}`, `POST /quote`, `GET /shipping/options` | Đã nối với adapter cho tìm kiếm và chi tiết. Báo giá và phí giao hàng phía STATIX đã có, adapter UCP chưa gọi |
| Giữ hàng theo số thứ tự | Mặc định 10 phút, gia hạn một lần (BRU-005). Khớp với holds và `extend_checkout` của UCP |
| Luật người mua | Cần email đã xác minh, số điện thoại đã xác minh, và lời mời khi đang mở sớm (hoặc là founder). Có giới hạn số lượng mỗi tài khoản |
| Mua trên website | Checkout, thanh toán giả, đơn hàng, hủy, hoàn tiền (M4, M5). Chưa có VNPay, MoMo, COD thật |

| Chưa thấy trong `src/app/api` | Cần cho UCP |
|---|---|
| OAuth 2 (trang đăng nhập cho UCP, đổi mã lấy token, làm mới token, `/me`, `/me/addresses`) | Liên kết tài khoản và trang xác nhận. Hiện chỉ có đăng nhập của chính STATIX (next-auth) |
| API checkout, đặt đơn, tra đơn theo khóa, hủy, tra hoàn tiền cho máy gọi | Chạy bằng server action của website, chưa có API cho UCP |
| Idempotency-Key khi đặt đơn và hủy | Quy tắc cứng 4 và 5 của UCP |
| Webhook có chữ ký | Đơn đã trả tiền, đổi trạng thái, đã hủy |
| Trang thanh toán trả về `payment_url` | UCP chỉ theo dõi trạng thái, không xử lý tiền (ADR-008) |
| `drop_number` trong sản phẩm của `/api/shop` | Để adapter biết gọi `/api/drops/{number}` nào |

Điều này nghĩa là phần B cần **làm việc ở cả hai repo**, và phần lớn việc nặng nằm ở STATIX.

**Cập nhật 10/12/2026:** các việc ở bảng trên đã làm xong ở cả hai repo ngày 02 và 03/12 (liên kết tài khoản, báo giá và giữ hàng, đơn hàng, hủy, webhook), đã chạy thử thật với STATIX. Còn kiểm tra `drop_number` trong `/api/shop` khi làm phần A.

## 4. Thứ tự làm

Mốc ngày ban đầu ở bảng dưới. Cập nhật 10/12/2026: giai đoạn 0 và 2 xong; còn lại theo lịch mới ở cuối mục này.

| Giai đoạn | Việc | Ở repo | Ngày (dự kiến) |
|---|---|---|---|
| 0 | Duyệt ADR-011 (PR #16) và kế hoạch này. Trả lời các quyết định ở mục 6 | UCP | 02 đến 04/12 |
| 1 | Trạng thái đợt bán: sàn giả có chế độ drop (test bằng `/_admin/clock`), adapter STATIX gọi `/api/drops`, catalog, `upcoming` và `early_access`. STATIX thêm `drop_number` | UCP, STATIX | 04 đến 08/12 |
| 2 | STATIX làm OAuth cho UCP, API checkout, đơn, hủy, webhook, trang thanh toán. UCP viết phần còn lại của adapter, chạy bộ test hợp đồng adapter với cả hai sàn | STATIX, UCP | 08 đến 15/12 |
| 3 | `watch_drop`, DropWatcher, 4 event, 2 tool MCP | UCP | 12 đến 16/12 |
| 4 | Gia cố (mục C), chạy thử cả quy trình trên STATIX bằng một đợt giả | UCP | 12 đến 18/12 |
| 5 | Diễn tập, sửa lỗi, đóng băng. Deploy nếu muốn demo công khai | cả hai | 18 đến 19/12 |

Giai đoạn 2 là rủi ro lớn nhất về lịch. Nếu trễ, phần mua qua UCP có thể rớt khỏi Drop 001 trong khi phần A (báo trạng thái, theo dõi) vẫn chạy được.

**Lịch mới (10/12/2026):**

| Giai đoạn | Việc | Trạng thái | Ngày (dự kiến) |
|---|---|---|---|
| 0 | Duyệt ADR-011 và kế hoạch | Xong (PR #16) | 10/12 |
| 2 | Mua qua STATIX | Xong (PR #14 đến #22) | 02 đến 03/12 |
| 1 và 3 | Phần A: trạng thái đợt bán, `watch_drop`, DropWatcher, event, tool MCP | Chưa làm | 10 đến 14/12 |
| 4 | Gia cố (phần C), chạy thử với một đợt giả | Chưa làm | 14 đến 18/12 |
| 5 | Diễn tập, sửa lỗi, đóng băng | Chưa làm | 18 đến 19/12 |

## 5. Việc theo từng phần

### A. Đợt bán (UCP)
- Cập nhật ADR-011 thành quyết định cuối, rồi sửa `specs/openapi.yaml`, `specs/APISpecs.md`, `AGENTS.md` mục 8 và `CHANGELOG.md` cùng lúc với code (đúng quy tắc của repo).
- `catalog.drop_watches`, DropWatcher dùng `FOR UPDATE SKIP LOCKED` như `OrderSyncWorker`, event qua outbox.
- Trạng thái luôn lấy từ sàn (với STATIX là `serverNow` của nó), UCP không tính từ đồng hồ riêng.

### B. Mua qua STATIX
- **UCP:** các phương thức adapter còn lại (`get_quote`, `shipping_options`, `create_checkout`, `place_order`, `get_order`, `get_order_by_key`, `cancel_order` có `onlyIfUnpaid`, `renew_hold`, `release_hold`), webhook `parse_event`, cấu hình OAuth cho STATIX.
- **STATIX:** các việc ở bảng "chưa thấy" ở mục 3. Việc này nằm ở repo STATIX và theo kế hoạch của chính nó.
- Người dùng cần có tài khoản STATIX đã xác minh email và điện thoại. UCP không tạo hộ và Agent không được lời mời mở sớm.

### C. Gia cố (UCP)
- Circuit breaker và timeout riêng cho từng adapter (ADR-009). Đã xong cùng phần B (PR #20).
- Redis cho rate limit và quota của Agent, có bộ giới hạn cục bộ khi Redis sập (đã có trong bảng kiểm thử của AGENTS.md).
- `search_products` nhiều sàn: trả `partial: true` khi một sàn không trả lời.
- Gỡ nốt các điểm đã ghi trong PROGRESS.md: relay không có dead-letter, token bị sàn từ chối nhưng UCP tưởng còn hạn, đơn bị sàn từ chối khi đối soát biến mất không để lại dấu vết.

## 6. Quyết định cần Khang

1. **Ba câu của ADR-011:** đã quyết 10/12/2026: thêm `upcoming`; theo dõi không cần UserLink (chỉ cần `read_catalog`, `/events` lọc theo quyền); nhịp 5 phút / 15 giây / 30 giây và 20 theo dõi là giá trị khởi điểm.
2. **Mở sớm:** UCP chỉ hiển thị `early_access` và `requires`, hay còn phải xử lý lời mời? Đề xuất: chỉ hiển thị. Lời mời gắn với tài khoản STATIX, không phải việc của UCP. Chưa quyết.
3. **Phần STATIX của B:** xong (02 và 03/12).
4. **Thanh toán:** dùng thanh toán giả của STATIX (UCP chỉ theo dõi trạng thái), đã làm như vậy ở phần B.
5. **Deploy:** có cần công khai trước Drop 001 để demo không? Chưa quyết, để sau.

## 7. Rủi ro

| Rủi ro | Cách giảm |
|---|---|
| Việc ở STATIX trễ | Làm A trước, B tách được. Chạy thử với đợt giả sớm |
| Giữ hàng 10 phút của STATIX ngắn hơn TTL checkout 30 phút | `expires_at` của UCP đã là mức sớm hơn của hai giá trị. Thử đúng trường hợp hết hạn giữa chừng |
| Lượng gọi tăng vọt lúc mở | Nhịp kiểm tra tối thiểu 15 giây, giới hạn theo dõi mỗi Agent, circuit breaker |
| Agent bị coi là bot giành hàng | Không tự mua khi mở, người dùng vẫn xác nhận trên trang xác nhận (quy tắc cứng 2) |
| STATIX đổi API | Bộ test hợp đồng adapter chạy với STATIX thật trên máy |
| Hết đợt giữa lúc người dùng đang xác nhận | Đã có `UCP_INSUFFICIENT_STOCK`, hiển thị rõ trên trang xác nhận |

## 8. Kiểm thử và tiêu chí xong

- Sàn giả ở chế độ drop, dùng `/_admin/clock` để đi qua từng trạng thái mà không phải chờ.
- Bộ test hợp đồng adapter (AGENTS.md mục 9) chạy với cả sàn giả và STATIX.
- Các kịch bản của mục 9 trong AGENTS.md vẫn đạt, thêm: theo dõi một đợt rồi nhận `DropOpened`, UCP sập đúng lúc mở thì khi chạy lại vẫn báo, đợt bán đóng khi đang theo dõi.
- **Xong khi:** một Agent qua Claude theo dõi Drop 001 (hoặc một đợt giả), được báo khi mở, tạo checkout, người dùng xác nhận trên trang xác nhận, trả tiền ở STATIX và đơn thành `placed` trong UCP. Mọi test đạt trên CI.

## 9. Việc kế tiếp

Kế hoạch và ADR-011 đã duyệt (10/12/2026). Bắt đầu phần A trên nhánh `v1.2-drops`. Mỗi giai đoạn một nhánh riêng và một PR, theo quy trình của repo.
