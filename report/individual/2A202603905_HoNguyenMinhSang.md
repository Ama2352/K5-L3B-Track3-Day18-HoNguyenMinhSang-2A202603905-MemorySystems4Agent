# Báo cáo cá nhân — Day18 Track3: Memory Systems for AI Agent

## Thông tin và cách tái hiện

- **Họ và tên** Hồ Nguyễn Minh Sang
- **MSSV** 2A202603905
- **Link repo và commit code đã chạy** Commit `614df8cd215bf0347baa9fc2ad428590dde6458b`. [Repo GitHub](https://github.com/Ama2352/K5-L3B-Track3-Day18-HoNguyenMinhSang-2A202603905-MemorySystems4Agent)
- **Python, hệ điều hành, lệnh cài đặt và chạy** Windows 11, Python 3.13.5, pytest 8.4.2, python-dotenv 1.0.1 và tabulate 0.9.0. Benchmark core ép offline, dùng ngưỡng compact mặc định 600 token ước lượng và giữ 4 message gần nhất.

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r lab/config/requirements.txt
.venv/Scripts/python.exe lab/tools/check_frozen.py
.venv/Scripts/python.exe lab/tools/test_lab.py lab/tests/autograder -q
.venv/Scripts/python.exe lab/tools/test_lab.py lab/tests/student -q
.venv/Scripts/python.exe lab/tools/test_lab.py -q
.venv/Scripts/python.exe lab/src/benchmark.py
.venv/Scripts/python.exe lab/src/benchmark.py
```

## Thiết kế CP1–CP3

- **Short-term.** `BaselineAgent._reply_offline` lưu message theo cặp user và thread, rồi đọc các lượt của user trong thread khi cần recall. Advanced dùng các message gần nhất cùng bản tóm tắt và hồ sơ. Counter lấy tổng theo tên thread đã truyền vào API.
- **Persistent.** `UserProfileStore` dùng mã hex UTF-8 chữ thường cho ID thư mục để phân biệt cả hai ID chỉ khác chữ hoa/thường trên Windows. Đường dẫn hồ sơ phải ở đúng vị trí và không được trỏ qua liên kết. File Markdown chứa một dòng cho mỗi fact, ghi vào file tạm trước khi thay bản cũ. `extract_profile_updates` nhận diện lời khẳng định, bỏ câu hỏi và bỏ phần phủ định hoặc nhiễu. Lời đính chính thay dòng cùng trường. Khi trả lời, hồ sơ trên đĩa được ưu tiên nếu một thread khác đã cập nhật fact mà summary chưa biết.
- **Compact.** `CompactMemoryManager.append` dùng tổng token của summary và message để xác định khi nào nén. Khi vượt ngưỡng và có lượt cũ để nén, manager giữ nguyên phần recent, gộp fact từ summary trước với các lượt cũ và giữ tối đa sáu trích đoạn ngắn. Ngưỡng kích hoạt vẫn có thể bị vượt nếu một lượt dài hoặc phần recent đã lớn.

[Lưu hồ sơ và compact](../../lab/src/memory_store.py) · [Baseline](../../lab/src/agent_baseline.py) · [Advanced](../../lab/src/agent_advanced.py)

## Hai bảng benchmark CP4

Python cộng token bằng `ceil(số ký tự sau chuẩn hóa NFC và khoảng trắng / 4)`. Agent tokens chỉ cộng user và assistant một lần mỗi lượt. Prompt tokens cộng ngữ cảnh mỗi lượt, gồm lịch sử của Baseline hoặc hồ sơ, summary và recent của Advanced. Tin user hiện tại được tính một lần trong ngữ cảnh. Cả hai tổng và số compaction đều bao gồm lượt recall.

Recall chuẩn hóa NFC và `casefold()` rồi cho `1` nếu có đủ chuỗi mong đợi, `0.5` nếu có một phần và `0` nếu không có chuỗi khớp hoặc danh sách rỗng. Quality cho `0` khi không có chuỗi khớp. Với `m` chuỗi khớp trên `n` chuỗi kỳ vọng, quality là `4 × m/n` cộng thêm `1` nếu câu trả lời dài tối đa 45 token ước lượng. Cả hai điểm là trung bình trên các câu recall. Memory growth là tổng chênh lệch số byte hồ sơ của mọi user trong suite.

Mỗi agent và suite dùng thư mục state tạm mới. Hai agent nhận cùng thứ tự lượt. Sau mỗi conversation, runner hỏi recall ngay và tạo một thread mới cho từng câu. Profile giữ lại trong cùng suite để user có thể tích lũy fact qua nhiều conversation. Hai lần chạy cho output giống nhau từng byte. [Runner](../../lab/src/benchmark.py) · [Log benchmark](../../lab/results/benchmark.txt)

### Standard (10 conversations, 101 turns, 14 recall questions)

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2326 | 10815 | 0.0000 | 0.00 | 0 | 0 |
| Advanced | 2491 | 18928 | 1.0000 | 5.00 | 417 | 0 |

### Long-Context Stress (1 conversations, 16 turns, 3 recall questions)

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2544 | 21274 | 0.0000 | 0.00 | 0 | 0 |
| Advanced | 2621 | 8933 | 1.0000 | 4.67 | 399 | 10 |

## Phân tích và test CP5

- **Hội thoại ngắn.** Standard không nén lần nào. Advanced tốn thêm 8.113 prompt token, khoảng 75,0%, so với Baseline. Hồ sơ được đọc vào prompt nhiều lần, đổi lại Advanced trả lời được 14/14 câu recall ở thread mới. Baseline chỉ tìm fact trong thread hiện tại.
- **Hội thoại dài.** Stress nén 10 lần, giảm từ 21.274 xuống 8.933 prompt token, khoảng 58,0%. Advanced vẫn trả lời đủ 3/3 câu recall. Agent tokens tăng 77 vì câu trả lời recall mang nhiều thông tin hơn. Test dài dùng cùng nội dung và so cả hai bộ đếm để kiểm tra hiệu quả của compact với lượng token hội thoại bằng nhau.
- **Dung lượng và giới hạn.** Advanced thêm 417 byte hồ sơ ở Standard và 399 byte ở Stress. Bản ghi mỗi trường được thay thế khi đính chính, nên kích thước phụ thuộc số trường và độ dài giá trị. Summary cắt trích đoạn ngắn nên có thể mất ví dụ, luận cứ hoặc sắc thái. Recall Stress chỉ hỏi các trường hồ sơ mà agent nhận diện được. Kết quả không đo mức nhớ các chủ đề tin tức hay thông tin tự do trong summary. So khớp chuỗi có thể cộng điểm cho câu nhắc cả fact đúng lẫn fact đã cũ. Estimator và quality chỉ phục vụ so sánh offline, không phản ánh hóa đơn API hay chất lượng ngữ nghĩa của LLM.
- **Bốn test cá nhân.** CRUD kiểm tra thay đúng một lần và tách ID hoa/thường. Test compact xác nhận nhiều lần nén vẫn giữ fact ban đầu cùng phần đuôi nguyên vẹn. Test recall tạo Advanced instance mới, xác minh đính chính địa điểm, bỏ qua lời đùa, chuyến đi họp và thông tin của người khác, đồng thời tách user dùng chung tên thread. Test prompt đối chiếu hai agent trên một chuỗi dài.
- **Lỗi đã kiểm lại.** Câu yêu cầu nhắc lại không có dấu hỏi từng bị trích thành fact và ghi đè tên hoặc thú cưng. Bộ lọc nhận diện lời yêu cầu và cụm từ hỏi trước khi trích fact. Test recall kiểm tra câu trả lời và so nội dung `User.md` trước và sau câu hỏi. Kiểm tra độc lập cũng phát hiện đích chuyển chỗ ở từng bị nhận thành nghề. Sửa cách phân loại đích đến và xác nhận test correction chuyển từ fail sang pass.

[Test cá nhân](../../lab/tests/student/test_agents.py) · [Log core](../../lab/results/pytest-core.txt) · [Log test cá nhân](../../lab/results/pytest-student.txt)

## Bonus và tự đánh giá

| Tiêu chí | Điểm tự chấm | Bằng chứng |
|---|---:|---|
| C1 — Estimator | 5/5 | Chuẩn hóa và dùng chung trong cả hai agent. |
| C2 — CRUD hồ sơ | 10/10 | Kiểm tra đọc lại, sửa một lần, cách ly và đường dẫn. |
| C3 — Compact | 15/15 | Giữ recent, kế thừa fact và giảm prompt ở Stress. |
| C4 — Baseline | 10/10 | Nhớ trong thread và có counter, không tạo hồ sơ. |
| C5 — Persistent recall | 15/15 | Recall sau khi tạo instance mới và tính hồ sơ trong prompt. |
| C6 — Correction và tách user | 10/10 | Test correction, nhiễu, câu hỏi và user độc lập. |
| C7 — Chỉ số | 10/10 | Sáu chỉ số, quality có công thức, recall chuẩn hóa. |
| C8 — Giao thức | 10/10 | Test spy, hai suite và hai lần chạy trên state sạch. |
| C9 — Test cá nhân | 5/5 | Bốn test có assertion hành vi cùng log. |
| C10 — Báo cáo và bằng chứng | 10/10 | Hai bảng, phân tích, log thật và hướng dẫn tái hiện. |

- **Tổng điểm bắt buộc C1–C10** 100/100 theo tự đối chiếu kỹ thuật với rubric.
- **Bonus B1–B3** 10/10 theo tự đối chiếu kỹ thuật. B1 3/3, B2 3/3 và B3 4/4.
- **Giới hạn còn lại** Trích xuất fact và mức tin cậy dựa trên mẫu câu. Summary có thể mất chi tiết của các lượt cũ. Recall Stress đo khả năng nhớ các trường đã chọn trong hồ sơ.

### B1 — Ngưỡng tin cậy

`PROFILE_CONFIDENCE_THRESHOLD` mặc định là `0.70`. Câu khẳng định trực tiếp được chấm `0.95`, câu có dấu hiệu do dự như “có lẽ” được chấm `0.45`. Agent chỉ ghi fact nếu điểm đạt ngưỡng. Câu hỏi và nhiễu rõ ràng vẫn qua bộ lọc trích xuất trước khi được lưu.

Test cho cùng câu “Có lẽ mình sống ở Huế” vào hai cấu hình. Ở ngưỡng `0.30`, agent nhớ Huế trong thread mới. Ở ngưỡng `0.70`, câu này không tạo hồ sơ. Câu xác nhận “Mình đang sống ở Đà Nẵng” được lưu, và câu dè dặt xuất hiện tiếp theo không ghi đè Đà Nẵng. Đây là heuristic theo câu, nên một fact đúng nhưng được diễn đạt dè dặt có thể bị bỏ qua. [Test bonus](../../lab/tests/student/test_bonus.py) · [Log test bonus](../../lab/results/bonus-tests.txt)

### B2 — Hết hạn fact trong hồ sơ

`PROFILE_TTL_SECONDS` mặc định là `0`, tức không hết hạn. Khi bật, hồ sơ ghi thời điểm xác nhận của từng fact trong chú thích Markdown. Lời xác nhận lại gia hạn trường tương ứng. Câu hỏi recall không gia hạn. Fact đã có từ trước và chưa có timestamp được giữ tới khi có lời xác nhận tiếp theo. TTL tác động đến hồ sơ bền vững, còn lịch sử của thread đang mở vẫn có thể chứa lượt cũ.

Test dùng đồng hồ giả với TTL 10 giây. Tên và nơi ở được ghi tại giây 100. Nơi ở được xác nhận lại ở giây 106. Sau khi khởi tạo lại agent ở giây 110, tên hết hạn và nơi ở vẫn được nhớ. Nơi ở còn ở giây 115, rồi hết hạn đúng giây 116. TTL ngắn giúp loại thông tin cũ nhưng có thể khiến agent quên một fact vẫn đúng nếu người dùng ít nhắc lại nó. [Log test bonus](../../lab/results/bonus-tests.txt)

Tái hiện B1 và B2 cùng các test live không cần mạng từ root repo.

```powershell
.venv/Scripts/python.exe lab/tools/test_lab.py lab/tests/student/test_bonus.py -v
```

### B3 — Live mode qua provider

Cả hai agent dùng `LabConfig.model` để khởi tạo chat model khi chọn live. Baseline gửi lịch sử của thread hiện tại. Advanced gửi phần recent, summary và hồ sơ khi có. Test mô phỏng provider xác nhận `force_offline` vẫn hoạt động và lời gọi live thất bại không ghi lượt dở dang vào bộ nhớ.

Đối chứng thật dùng Ollama cục bộ, model `qwen3:4b-instruct` và `langchain-ollama` 1.2.0. Mỗi hàng chạy trên state tạm riêng với cùng một lượt cung cấp hai fact giả lập và một câu recall ở thread mới. Cột token ước lượng dùng estimator core, còn cột provider lấy input token do model báo về cho hai lượt.

| Agent | Mode | Fresh-thread recall | Estimated prompt tokens | Provider input tokens | Seconds |
|---|---|---:|---:|---:|---:|
| Baseline | offline | 0.0 | 20 | — | 0.00 |
| Baseline | live | 0.0 | 140 | 186 | 4.06 |
| Advanced | offline | 1.0 | 44 | — | 0.02 |
| Advanced | live | 1.0 | 204 | 296 | 5.88 |

Lần chạy cục bộ không phát sinh phí API. Chi phí ở đây là tài nguyên máy và thời gian phản hồi. Thời gian trên là phép đo một lần và phụ thuộc việc model đã được nạp hay chưa. Với provider từ xa, hồ sơ và lịch sử được gửi vào prompt, có thể phát sinh phí token và rủi ro dữ liệu. Đối chứng chỉ dùng dữ liệu giả lập và xác nhận trên Ollama. [Log live](../../lab/results/bonus-live.txt)

Tái hiện khi Ollama đang chạy cục bộ và đã có model `qwen3:4b-instruct`. Dùng môi trường live riêng.

```powershell
python -m venv .venv/live
.venv/live/Scripts/python.exe -m pip install -r lab/config/requirements-live.txt
$env:LLM_PROVIDER = 'ollama'
$env:LLM_MODEL = 'qwen3:4b-instruct'
$env:LLM_TEMPERATURE = '0'
$env:OLLAMA_BASE_URL = 'http://127.0.0.1:11434'
$env:LAB_FORCE_OFFLINE = '0'
$env:PROFILE_TTL_SECONDS = '0'
$env:PROFILE_CONFIDENCE_THRESHOLD = '0.70'
.venv/live/Scripts/python.exe lab/src/benchmark.py --live
```

[Rubric](../../docs/RUBRIC.md)

## AI, tài liệu tham khảo và khó khăn

Codex hỗ trợ đối chiếu và hoàn thiện phần triển khai theo yêu cầu của từng checkpoint và rubric của lab. Tài liệu tham khảo gồm hợp đồng phép đo, hướng dẫn checkpoint, helper tiếng Việt và test có sẵn trong repo.

- **Cách tự kiểm chứng và kết quả** Mình đã tự chạy thử bài lab. Các lệnh tái hiện ở đầu báo cáo kiểm tra file khóa, chạy test và chạy benchmark. Log lưu trong repo ghi nhận 27 test core và 9 test cá nhân pass, gồm 4 test của CP5 và 5 ca bonus. Lần kiểm chứng toàn bộ có 56 test pass và 39/39 file khóa khớp. Hai lần chạy benchmark trên state sạch cho kết quả giống nhau.
- **Khó khăn khi thực hành** Cần phân biệt một fact bền vững với câu hỏi, lời đùa hoặc chuyến đi họp. Cụm “chuyển sang” cũng có thể chỉ đổi nơi ở hoặc đổi nghề. Test ngoài dataset đối chiếu hồ sơ sau từng câu gây nhiễu, gồm câu hỏi không có dấu hỏi, lời nói vui và chuyến đi gặp đối tác. Test cũng xác nhận Advanced đọc được giá trị mới sau khi tạo instance khác.
- **Quyết định thiết kế có thể giải thích** Hồ sơ Markdown giữ giá trị hiện tại của từng trường, còn bản tóm tắt giữ thông tin theo thread. Khi hai nguồn mâu thuẫn, agent ưu tiên hồ sơ để dùng được lời đính chính mới nhất, kể cả khi lời đính chính đến từ thread khác. Cách này giúp tra cứu qua phiên mới, nhưng việc đưa hồ sơ vào mỗi lượt làm tăng prompt token trong các hội thoại ngắn.

[Hợp đồng phép đo](../../docs/contracts.md) · [Hướng dẫn nộp](../../docs/SUBMISSION.md) · [Quy định](../../docs/RULES.md)
