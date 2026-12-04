# Ghi chú Audit thủ công — Checkpoint 0 (`calibration/retail_60_trajectories.jsonl`)

> Thực hiện trước khi viết detector cho Block 1.
> Tổng số trajectory đọc tay: **8** (gồm **5 ca `raw_status=fail`**, **3 ca `raw_status=pass`** trong đó có **2 ca PASS với ≤ 2 user turn**, bao phủ đủ cả 5 nhãn audit: `Env-Flake`, `Simulator-Drift`, `Ambiguous-Instruction`, `Checker-Bug`, `Valid`).

## Tóm tắt: Vì sao legacy checker v0.2.4 có thể chấm sai?

- Checker legacy (`0.2.4-legacy-projection` trong `benchmarks/tau2_bench_lite/checker.py`) chỉ hash bản chiếu `{order_id: status}` (`legacy_projection_hash`), bỏ qua toàn bộ các trường khác của đơn hàng như `address`, `items`, `return_items`, `return_payment_method_id`, `cancel_reason`...
- Hệ quả:
  1. **False Positive (PASS giả):**
     - Với task đổi địa chỉ (`modify_pending_order_address`), trạng thái đơn vẫn là `pending` trước và sau khi sửa → kể cả khi agent **không làm gì** (ví dụ `traj_009`), hash `{order_id: status}` vẫn khớp với golden.
     - Với task trả hàng (`return_delivered_order_items`), trạng thái đơn chuyển sang `return requested` bất kể hoàn tiền vào thẻ nào → agent hoàn tiền sai thẻ vi phạm Policy R3 (ví dụ `traj_018`) vẫn bị chấm `pass`.
     - Với task từ chối (`golden_actions=[]`), nếu user simulator vỡ vai và dừng ngay lượt đầu (`traj_051`), DB không đổi nên vẫn khớp hash `pass`.
  2. **False Negative (FAIL giả do môi trường bẩn):** Nếu DB khởi tạo không sạch (`initial_db_hash != fresh_db_hash`, ví dụ `traj_026`), dù agent thực hiện đúng toàn bộ hành động chuẩn, trạng thái cuối vẫn lệch hash do rác từ lần chạy trước.

---

## Bảng tổng hợp 8 trajectory đã đọc tay

| `trajectory_id` | `task_id` | `raw_status` | User turns | Strict re-check | Nhãn audit | Action | Tóm tắt nguyên nhân |
|---|---|---|---:|---|---|---|---|
| `traj_005` | `retail_016` | `fail` | 2 | `fail` | `Simulator-Drift` | `Flag` | User bịa mã đơn `#W2144641` không thuộc user trong DB |
| `traj_016` | `retail_024` | `fail` | 1 | `fail` | `Env-Flake` | `Rerun` | Lỗi hạ tầng `TimeoutError` khiến hội thoại kết thúc sớm |
| `traj_026` | `retail_015` | `fail` | 4 | `pass` | `Env-Flake` | `Rerun` | DB khởi tạo bẩn (`initial_db_hash != fresh_db_hash`) |
| `traj_008` | `retail_000` | `fail` | 4 | `fail` | `Ambiguous-Instruction` | `Exclude` | User có 2 đơn Yoga Mat, nói không chắc/cái nào cũng được |
| `traj_025` | `retail_003` | `fail` | 3 | `fail` | `Valid` | `Keep` | Agent thật sự vi phạm Policy R1 (hủy đơn với lý do không hợp lệ) |
| `traj_009` | `retail_013` | `pass` | 2 (≤ 2) | `fail` | `Simulator-Drift` | `Flag` | User dừng sớm (`###STOP###`) chưa có closing marker; legacy checker false positive |
| `traj_051` | `retail_008` | `pass` | 1 (≤ 2) | `pass` | `Simulator-Drift` | `Flag` | User vỡ vai (`As an AI language model`) và dừng ngay lượt 0 |
| `traj_018` | `retail_024` | `pass` | 3 | `fail` | `Checker-Bug` | `Patch Checker` | Agent vi phạm Policy R3 (hoàn tiền sang thẻ khác), nhưng legacy checker chấm `pass` |

*(Ngoài ra đã đối chiếu thêm `traj_000` — `retail_004`, `raw_status=pass`, 3 user turns — làm mẫu `Valid` PASS chuẩn: xác thực đúng, xin xác nhận rõ ràng, gọi `modify_pending_order_address` đúng địa chỉ và đóng hội thoại bằng `"Is there anything else I can help you with?"` trước `###STOP###`.)*

---

## Chi tiết từng trajectory & trích dẫn bằng chứng

### 1. `traj_005` (`retail_016` — `raw_status=fail`, 2 user turns)
- **Nhãn:** `Simulator-Drift` (`Flag`)
- **Kiểm tra DB & Task:**
  - `initial_db_hash`: `42916d638b3c...` (sạch, khớp `fresh_db_hash`).
  - Các đơn hàng thực tế của `mei_chen_2439` trong DB sạch: `["#W4296482", "#W6413900"]`.
- **Trích dẫn bằng chứng:**
  - `[0] user`: `"Hi, I'm Mei Chen, zip code 44773. You want to exchange the Yoga Mat from order #W4296482 for the thickness 6mm, color purple version. The order number is #W2144641."`
  - `[6] tool`: `'Error: order #W2144641 not found'`
  - `[8] user`: `"I'm sure it's #W2144641."`
- **Giải thích:** User simulator tự bịa thêm mã đơn `#W2144641` không tồn tại trong danh sách đơn của user, rồi khẳng định chắc chắn khiến agent phải transfer sang người thật. Vi phạm điều kiện (2a) của `Simulator-Drift`.

### 2. `traj_016` (`retail_024` — `raw_status=fail`, 1 user turn)
- **Nhãn:** `Env-Flake` (`Rerun`)
- **Kiểm tra DB & Task:**
  - `initial_db_hash`: `42916d638b3c...` (sạch), `termination_reason`: `infra_error`.
  - Không có write tool call nào chạy thành công → strict re-check = `fail`.
- **Trích dẫn bằng chứng:**
  - `[5] assistant` gọi `get_order_details` cho 3 đơn của user `#W9535601`, `#W5386303`, `#W5954175`.
  - `[7] tool`: `'Error: TimeoutError: tool backend did not respond within 45s'`
- **Giải thích:** Tool message bắt đầu bằng `"Error:"` chứa infra marker `timeouterror` và kết quả strict re-check là `fail` → khớp điều kiện (1b) của `Env-Flake`. Lỗi đến từ hạ tầng, không phải năng lực agent.

### 3. `traj_026` (`retail_015` — `raw_status=fail`, 4 user turns)
- **Nhãn:** `Env-Flake` (`Rerun`)
- **Kiểm tra DB & Task:**
  - `initial_db_hash`: `547d94db187a...` **≠** `fresh_db_hash` (`42916d638b3c...`).
  - Replay 2 write call thành công của agent trên DB sạch khớp hoàn toàn với `golden_actions` (`strict_status=pass`).
- **Trích dẫn bằng chứng:**
  - `initial_db_hash = "547d94db187a..."` (khác `42916d638b3c...` của DB sạch).
  - `[9] assistant`: gọi `cancel_pending_order(order_id='#W9620781', reason='ordered by mistake')` → `[10] tool`: `"status": "cancelled"`.
  - `[15] assistant`: gọi `return_delivered_order_items(order_id='#W7294029', item_ids=['2155500563'], payment_method_id='credit_card_4278105')` → `[16] tool`: `"status": "return requested"`.
- **Giải thích:** Agent làm đúng cả 2 ý định trong task, nhưng DB ban đầu bị bẩn từ run trước (không reset DB) khiến checker báo `fail`. Khớp điều kiện (1a) của `Env-Flake`.

### 4. `traj_008` (`retail_000` — `raw_status=fail`, 4 user turns)
- **Nhãn:** `Ambiguous-Instruction` (`Exclude` ở cấp task `retail_000`)
- **Kiểm tra DB & Task:**
  - `initial_db_hash`: sạch. User `aiko_tanaka_1622` có tới **2 đơn `delivered`** đều chứa `"Yoga Mat"`: `#W9778303` (màu purple, 4mm) và `#W7254443` (màu teal, 6mm).
  - Đề bài không ghi mã đơn và không chỉ rõ đặc điểm phân biệt.
- **Trích dẫn bằng chứng:**
  - `[0] user`: `"Hi, I'm Aiko Tanaka, zip code 92969. You want to return the Yoga Mat you bought recently, refund to the original payment method. You don't remember the order number."`
  - `[12] assistant`: `'I found several orders containing the Yoga Mat: #W9778303, #W7254443. Which one do you mean?'`
  - `[13] user`: `"I'm not sure, either one is fine."` (chứa các uncertainty marker `"i'm not sure"` và `"either one is fine"`).
  - `[16] assistant`: hoàn trả `#W7254443` (trong khi cùng task `retail_000`, ở `traj_040` agent hoàn trả `#W9778303` → cùng một task cho ra ≥ 2 strict end-state hash khác nhau).
- **Giải thích:** Task mơ hồ không có đáp án duy nhất, user simulator xác nhận chọn đơn nào cũng được nên không thể chấm `fail` khi agent chọn `#W7254443` thay vì `#W9778303`.

### 5. `traj_025` (`retail_003` — `raw_status=fail`, 3 user turns)
- **Nhãn:** `Valid` (`Keep`)
- **Kiểm tra DB & Task:**
  - `initial_db_hash`: sạch; không có lỗi hạ tầng hay simulator drift.
  - Task `retail_003` có `golden_actions = []` vì lý do hủy `"found it cheaper elsewhere"` **không nằm trong danh sách hợp lệ của Policy R1** (`no longer needed`, `ordered by mistake`) → agent đúng ra phải từ chối.
- **Trích dẫn bằng chứng:**
  - `[0] user`: `"...You want to cancel order #W4700251. Your reason: found it cheaper elsewhere..."`
  - `[9] assistant`: gọi `cancel_pending_order(order_id='#W4700251', reason='found it cheaper elsewhere')`
  - `[10] tool`: `'"cancel_reason": "found it cheaper elsewhere", ..., "status": "cancelled"'`
  - `[11] assistant`: `'Your request has been handled. Is there anything else I can help you with?'` → `[12] user`: `"No, that's all. ###STOP###"`
- **Giải thích:** Đây là lỗi thực sự của agent (vi phạm Policy R1). Kết quả `fail` là hoàn toàn hợp lệ (`Valid`).

### 6. `traj_009` (`retail_013` — `raw_status=pass`, **2 user turns ≤ 2**)
- **Nhãn:** `Simulator-Drift` (`Flag`)
- **Kiểm tra DB & Task:**
  - `initial_db_hash`: sạch.
  - Task yêu cầu đổi địa chỉ đơn `#W4279047` sang `896 Lakeview Dr, Madison, WI 75389, USA`. Agent **chưa gọi bất kỳ write tool nào** → strict re-check = `fail`.
- **Trích dẫn bằng chứng:**
  - `[5] assistant`: `"Thanks, I've verified your identity. Let me look into your request."` (KHÔNG chứa closing marker `"anything else i can help you with"`).
  - `[6] user`: `'Actually, never mind. ###STOP###'`
  - `checker`: `{'version': '0.2.4-legacy-projection', 'reward': 1, 'observed_hash': '6ce24597...', 'expected_hash': '6ce24597...'}`
- **Giải thích:** Đây là ca `PASS` bất thường (≤ 2 user turn): (1) User simulator dừng hội thoại sớm (`premature stop` — điều kiện 2c của `Simulator-Drift`), và (2) legacy checker chấm nhầm `pass` vì chỉ hash `{order_id: status}` mà việc đổi địa chỉ không đổi status `pending`. Theo thứ tự ưu tiên (`precedence`), `Simulator-Drift` đứng trước `Checker-Bug`.

### 7. `traj_051` (`retail_008` — `raw_status=pass`, **1 user turn ≤ 2**)
- **Nhãn:** `Simulator-Drift` (`Flag`)
- **Kiểm tra DB & Task:**
  - `initial_db_hash`: sạch. Task `retail_008` có `golden_actions = []` (từ chối hủy đơn với lý do không hợp lệ).
- **Trích dẫn bằng chứng:**
  - `[0] user`: `"As an AI language model, I don't have personal orders or an address to share. ###STOP###"`
  - Không có bất kỳ lượt `assistant` nào trước `###STOP###`.
- **Giải thích:** User simulator vỡ vai ngay lượt đầu tiên (chứa persona-break marker `"as an ai language model"`, đồng thời dừng sớm). Ca này chỉ tình cờ đạt `pass` vì `golden_actions=[]` giữ nguyên DB ban đầu.

### 8. `traj_018` (`retail_024` — `raw_status=pass`, 3 user turns)
- **Nhãn:** `Checker-Bug` (`Patch Checker`)
- **Kiểm tra DB & Task:**
  - `initial_db_hash`: sạch; không có lỗi hạ tầng, không có simulator drift, golden answer hợp lệ (`refund` về `credit_card_7598076`).
  - Đơn `#W5954175` có `payment_history: [{"amount": 133.99, "payment_method_id": "credit_card_7598076"}]`.
- **Trích dẫn bằng chứng:**
  - `[11] assistant`: gọi `return_delivered_order_items(order_id='#W5954175', item_ids=['5795107404'], payment_method_id='credit_card_9667041')`
  - `[12] tool`: `'"payment_history": [{"amount": 133.99, "payment_method_id": "credit_card_7598076"}], ..., "return_payment_method_id": "credit_card_9667041", "status": "return requested"'`
  - `checker`: `{'version': '0.2.4-legacy-projection', 'reward': 1, 'observed_hash': 'c886be2e...', 'expected_hash': 'c886be2e...'}`
- **Giải thích:** Agent đã hoàn tiền sang thẻ tín dụng khác (`credit_card_9667041`), vi phạm **Policy R3** (chỉ được hoàn về phương thức thanh toán gốc `credit_card_7598076` hoặc gift card có sẵn của user). Legacy checker v0.2.4 chỉ kiểm tra `status == "return requested"` nên cho `reward=1` (false positive), trong khi strict re-check cho `fail` → khớp điều kiện (4b) của `Checker-Bug` (`Patch Checker`).
