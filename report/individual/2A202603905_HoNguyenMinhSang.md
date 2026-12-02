# Báo cáo cá nhân — Day18 Track3: Memory Systems for AI Agent

## Thông tin và tái hiện

- Họ và tên ghi theo repo là Ho Nguyen Minh Sang. MSSV `2A202603905`.
- Repo `Ama2352/K5-L3B-Track3-Day18-HoNguyenMinhSang-2A202603905-MemorySystems4Agent`, giữ tên theo xác nhận của người học. Commit chứa code, benchmark và test cá nhân đã chạy là `20e8e8daff48275de05d345ce7c7fffa5ab0349e`. Log nằm trong commit CP5. [Repo GitHub](https://github.com/Ama2352/K5-L3B-Track3-Day18-HoNguyenMinhSang-2A202603905-MemorySystems4Agent)
- Môi trường Windows 11, Python 3.13.5, pytest 8.4.2, python-dotenv 1.0.1 và tabulate 0.9.0. Benchmark ép offline, dùng ngưỡng compact mặc định 600 token ước lượng và giữ 4 message gần nhất.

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

## Thiết kế bộ nhớ

- **Short-term.** `BaselineAgent._reply_offline` lưu message theo cặp user và thread, rồi đọc các lượt của user trong thread khi cần recall. Advanced dùng các message gần nhất cùng bản tóm tắt và hồ sơ. Counter lấy tổng theo tên thread đã truyền vào API.
- **Persistent.** `UserProfileStore` dùng mã hex UTF-8 chữ thường cho ID thư mục để phân biệt cả hai ID chỉ khác chữ hoa/thường trên Windows. Đường dẫn hồ sơ phải ở đúng vị trí và không được trỏ qua liên kết. File Markdown chứa một dòng cho mỗi fact, ghi vào file tạm trước khi thay bản cũ. `extract_profile_updates` nhận diện lời khẳng định, bỏ câu hỏi và bỏ phần phủ định hoặc nhiễu. Lời đính chính thay dòng cùng trường. Khi trả lời, hồ sơ trên đĩa được ưu tiên nếu một thread khác đã cập nhật fact mà summary chưa biết.
- **Compact.** `CompactMemoryManager.append` dùng tổng token của summary và message để xác định khi nào nén. Khi vượt ngưỡng và có lượt cũ để nén, manager giữ nguyên phần recent, gộp fact từ summary trước với các lượt cũ và giữ tối đa sáu trích đoạn ngắn. Ngưỡng kích hoạt vẫn có thể bị vượt nếu một lượt dài hoặc phần recent đã lớn.

[Lưu hồ sơ và compact](../../lab/src/memory_store.py) · [Baseline](../../lab/src/agent_baseline.py) · [Advanced](../../lab/src/agent_advanced.py)

## Benchmark CP4

Python cộng token bằng `ceil(số ký tự sau chuẩn hóa NFC và khoảng trắng / 4)`. Agent tokens chỉ cộng user và assistant một lần mỗi lượt. Prompt tokens cộng ngữ cảnh mỗi lượt, gồm lịch sử của Baseline hoặc hồ sơ, summary và recent của Advanced. Tin user hiện tại được tính một lần trong ngữ cảnh. Cả hai tổng và số compaction đều bao gồm lượt recall.

Recall chuẩn hóa NFC và `casefold()` rồi cho `1` nếu có đủ chuỗi mong đợi, `0.5` nếu có một phần và `0` nếu không có chuỗi khớp hoặc danh sách rỗng. Quality cho `0` khi không có chuỗi khớp. Với `m` chuỗi khớp trên `n` chuỗi kỳ vọng, quality là `4 × m/n` cộng thêm `1` nếu câu trả lời dài tối đa 45 token ước lượng. Cả hai điểm là trung bình trên các câu recall. Memory growth là tổng chênh lệch số byte hồ sơ của mọi user trong suite.

Mỗi agent và suite dùng thư mục state tạm mới. Hai agent nhận cùng thứ tự lượt. Sau mỗi conversation, runner hỏi recall ngay và tạo một thread mới cho từng câu. Profile giữ lại trong cùng suite để user có thể tích lũy fact qua nhiều conversation. Hai lần chạy cho output giống nhau từng byte. [Runner](../../lab/src/benchmark.py) · [Log benchmark](../../lab/results/benchmark.txt)

## Standard (10 conversations, 101 turns, 14 recall questions)

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2326 | 10815 | 0.0000 | 0.00 | 0 | 0 |
| Advanced | 2491 | 18878 | 1.0000 | 5.00 | 417 | 0 |

## Long-Context Stress (1 conversations, 16 turns, 3 recall questions)

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2544 | 21274 | 0.0000 | 0.00 | 0 | 0 |
| Advanced | 2621 | 8933 | 1.0000 | 4.67 | 399 | 10 |

## Phân tích và kiểm thử

- **Hội thoại ngắn.** Standard không nén lần nào. Advanced tốn thêm 8.063 prompt token, khoảng 74,6%, so với Baseline. Hồ sơ được đọc vào prompt nhiều lần, đổi lại Advanced trả lời được 14/14 câu recall ở thread mới. Baseline chỉ tìm fact trong thread hiện tại.
- **Hội thoại dài.** Stress nén 10 lần, giảm từ 21.274 xuống 8.933 prompt token, khoảng 58,0%. Advanced vẫn trả lời đủ 3/3 câu recall. Agent tokens tăng 77 vì câu trả lời recall mang nhiều thông tin hơn. Test dài dùng cùng nội dung và so cả hai bộ đếm để kiểm tra hiệu quả của compact với lượng token hội thoại bằng nhau.
- **Dung lượng và giới hạn.** Advanced thêm 417 byte hồ sơ ở Standard và 399 byte ở Stress. Bản ghi mỗi trường được thay thế khi đính chính, nên kích thước phụ thuộc số trường và độ dài giá trị. Summary cắt trích đoạn ngắn nên có thể mất ví dụ, luận cứ hoặc sắc thái. Recall Stress chỉ hỏi các trường hồ sơ mà agent nhận diện được. Kết quả không đo mức nhớ các chủ đề tin tức hay thông tin tự do trong summary. So khớp chuỗi có thể cộng điểm cho câu nhắc cả fact đúng lẫn fact đã cũ. Estimator và quality chỉ phục vụ so sánh offline, không phản ánh hóa đơn API hay chất lượng ngữ nghĩa của LLM.
- **Bốn test cá nhân.** CRUD kiểm tra thay đúng một lần và tách ID hoa/thường. Test compact xác nhận nhiều lần nén vẫn giữ fact ban đầu cùng phần đuôi nguyên vẹn. Test recall tạo Advanced instance mới, xác minh đính chính địa điểm, bỏ qua lời đùa, chuyến đi họp và thông tin của người khác, đồng thời tách user dùng chung tên thread. Test prompt đối chiếu hai agent trên một chuỗi dài.
- **Lỗi đã kiểm lại.** Câu yêu cầu nhắc lại không có dấu hỏi từng bị trích thành fact và ghi đè tên hoặc thú cưng. Bộ lọc nhận diện lời yêu cầu và cụm từ hỏi trước khi trích fact. Test recall kiểm tra câu trả lời và so nội dung `User.md` trước và sau câu hỏi. Kiểm tra độc lập cũng phát hiện đích chuyển chỗ ở từng bị nhận thành nghề. Sửa cách phân loại đích đến và xác nhận test correction chuyển từ fail sang pass.

[Test cá nhân](../../lab/tests/student/test_agents.py) · [Log core](../../lab/results/pytest-core.txt) · [Log test cá nhân](../../lab/results/pytest-student.txt)

## Bonus và đối chiếu rubric

| Tiêu chí | Điểm kỹ thuật tự đối chiếu | Bằng chứng |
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

Đối chiếu kỹ thuật dự kiến `100/100`. Bonus B1–B3 `0/10` vì chưa thực hiện. Điểm và tính hợp lệ khi nộp do coach/TA xác nhận. [Rubric](../../docs/RUBRIC.md)

## AI, nguồn và phần cần tự kiểm chứng

Codex triển khai scaffold CP1–CP5, viết bốn test, chạy checker và benchmark, rồi soạn báo cáo theo yêu cầu của người học. Nguồn sử dụng gồm hợp đồng phép đo, hướng dẫn checkpoint, helper tiếng Việt và test có sẵn trong repo. Các log đính kèm là kết quả chạy thực tế của Codex. Phần người học tự kiểm chứng và giải thích khi vấn đáp còn cần xác nhận. Quy định lab giới hạn AI ở hỗ trợ kiến thức, gợi ý code và chẩn đoán lỗi, nên cần đối chiếu với coach trước khi dùng bản do Codex triển khai để nộp.

[Hợp đồng phép đo](../../docs/contracts.md) · [Hướng dẫn nộp](../../docs/SUBMISSION.md) · [Quy định](../../docs/RULES.md)
