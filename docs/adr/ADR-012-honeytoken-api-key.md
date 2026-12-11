# ADR-012: Honeytoken: khóa API mồi để phát hiện khóa bị lộ

| Field | Value |
|-------|-------|
| **Status** | Proposed (v1.2.1) |
| **Date** | 11/12/2026 |
| **Author** | Phạm Phú Khang (23520706) |

## Context

- Honeytoken là một thứ giả trông như bí mật thật (khóa, token) mà không người dùng hợp lệ nào chạm tới. Ai chạm vào thì có chuyện: khóa bị lộ, cấu hình bị đọc, bản sao lưu bị lấy. Nó chỉ **phát hiện**, không chặn.
- UCP chưa có cách nào biết một khóa API bị lộ. Khóa sai chỉ trả `UCP_UNAUTHORIZED`, và khóa thật bị lộ thì dùng được như bình thường.
- Khang đã nêu ý tưởng từ 24/11 và 02/12/2026 (ghi chú `31_honeytokens_sketch` trong vault). Bản phác chọn khóa API mồi làm mồi đầu tiên: rẻ nhất và ít báo nhầm nhất.
- Ràng buộc đang có: không log hay trả bí mật (quy tắc cứng 13); xác thực thật không được yếu đi (quy tắc cứng 11); mỗi context một schema (quy tắc cứng 8); sự kiện theo Agent thuộc về Agent nên không dùng chúng để chở cảnh báo hệ thống.

## Options Considered

### Option A: Không làm

**Cons:** khóa bị lộ chỉ được biết khi đã có thiệt hại.

### Option B: Chỉ khóa API mồi, cảnh báo vào bảng và log (chọn)

Một khóa trông như khóa thật (cùng định dạng), không thuộc Agent nào, được đặt ở nơi lẽ ra không ai đọc. Ai đưa khóa đó cho `/v1/auth/token` thì UCP ghi một cảnh báo và trả lời như khóa sai. **Pros:** nhỏ, không đổi hợp đồng API, không thêm mã lỗi. **Cons:** chỉ có ích khi khóa mồi thật sự được đặt ở đâu đó (xem Câu hỏi mở 2).

### Option C: Thêm token OAuth mồi, đường dẫn admin mồi, dòng dữ liệu mồi

**Hoãn.** Mỗi thứ cần chỗ để theo dõi (đường đọc dữ liệu, bản triển khai công khai) mà hiện chưa có. Đường dẫn mồi trên mạng mở gây nhiều báo động từ bot vô hại.

### Option D: Khóa mồi chặn địa chỉ gọi tới

**Từ chối.** Chặn dựa vào một khóa mà kẻ khác có thể cố ý đưa để làm người thật bị chặn. ADR này chỉ phát hiện.

## Decision

**Chọn Option B.** Không thêm phương thức `PlatformAdapter`, không thêm mã lỗi (vẫn 23), không đổi `specs/openapi.yaml`.

### 1. Lưu khóa mồi

- Bảng mới `identity.honeytokens` (id, `kind` = `api_key`, `planted_at` = chỗ đặt khóa, `key_hash`, `created_at`). Chỉ lưu **hash**, cùng hàm băm với khóa thật; khóa không bao giờ lưu dạng chữ.
- Công cụ dòng lệnh `python -m ucp.tools.honeytoken new --planted-at "<chỗ đặt>"` sinh khóa cùng định dạng khóa thật, in ra **một lần**, lưu hash. Không có API nào tạo hay liệt kê khóa mồi.

### 2. Khi có người đưa khóa

- `issue_token` tìm khóa thật như cũ. Chỉ khi **không thấy** mới tìm trong `identity.honeytokens` (một tìm kiếm có chỉ mục). Khóa thật không bị chậm đi.
- Trúng khóa mồi: trả đúng `UCP_UNAUTHORIZED` "invalid API key", cùng nội dung và cùng mã HTTP với khóa sai. **Việc ghi cảnh báo chạy sau khi đã trả lời** (background task), để một lần trúng mồi không chậm hơn một lần khóa sai.
- Khóa mồi không bao giờ cấp bất cứ thứ gì. Nó không phải một Agent.

### 3. Cảnh báo

- Bảng `identity.honeytoken_hits` (honeytoken_id, `source` = địa chỉ gọi tới, `first_seen`, `last_seen`, `hit_count`). **Không bao giờ lưu khóa** (quy tắc cứng 13).
- Giới hạn tần suất: mỗi cặp (khóa mồi, địa chỉ) chỉ cộng `hit_count` và cập nhật `last_seen`, và chỉ ghi **một dòng log WARNING** mỗi 10 phút. Kẻ quét không làm ngập log.
- Dòng log chỉ có loại, chỗ đặt, địa chỉ và số lần. Cảnh báo không đi qua event theo Agent.
- Xem cảnh báo bằng `python -m ucp.tools.honeytoken hits`.

### 4. Kiểm thử

Khóa mồi trả đúng như khóa sai (cùng body, cùng status); sinh cảnh báo mà không chứa khóa; lần trúng thứ hai trong 10 phút chỉ tăng `hit_count`; khóa thật vẫn hoạt động và không đụng bảng mồi; khóa mồi không đổi được thành JWT.

## Consequences

- Phát hiện được khóa bị lộ **nếu** khóa mồi nằm ở nơi bị đọc. Không có chỗ đặt thì không có tác dụng.
- Một lần tìm kiếm thêm cho mỗi khóa sai. Không đáng kể.
- Cảnh báo hiện chỉ là bảng và log: phải có người nhìn. Gửi tin (Telegram, email) cần Khang tự cấu hình, ngoài phạm vi ADR này.
- Thêm hai bảng ở schema `identity`. Không đổi hành vi hiện có.

## Câu hỏi mở (cần Khang quyết)

1. **Cảnh báo đi đâu?** Đề xuất bản đầu: bảng `honeytoken_hits` và log, xem bằng công cụ dòng lệnh. Gửi Telegram hoặc email để sau, khi có người đọc và chỗ chạy thật.
2. **Đặt khóa mồi ở đâu, và khi nào?** Chưa có triển khai công khai thì chưa có ai để bẫy. Đề xuất: xây ngay (nhỏ, có kiểm thử), nhưng chỉ đặt khóa mồi khi triển khai (bước 11): ví dụ trong một bản sao lưu `.env` hay dump cơ sở dữ liệu trên VPS. Không đặt trong repo công khai.
3. **Thêm mồi nào kế tiếp?** Đề xuất: chưa thêm. Token OAuth mồi chỉ có nghĩa khi có chỗ theo dõi; đường dẫn mồi chỉ sau khi triển khai.
