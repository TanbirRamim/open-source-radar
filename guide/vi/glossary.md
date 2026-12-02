# Bảng thuật ngữ

| Thuật ngữ | Ý nghĩa |
| --- | --- |
| **Assignee** | Người chịu trách nhiệm về một issue (người được giao). Issue đã có người được giao thường là đã có người nhận. |
| **Branch** | Một nhánh commit độc lập. Mỗi thay đổi nên làm trên một branch riêng. |
| **CI (continuous integration)** | Các bước kiểm tra tự động (test, linter, build) chạy trên mỗi pull request. |
| **CLA (Contributor License Agreement)** | Thỏa thuận pháp lý mà một số dự án yêu cầu trước khi nhận đóng góp. |
| **Clone** | Bản sao của repository được tải về máy tính của bạn. |
| **Code owner** | Người hoặc nhóm được tự động nhờ review các thay đổi ở một số tệp nhất định (`CODEOWNERS`). |
| **Commit** | Một bản lưu các thay đổi, kèm thông điệp mô tả chúng. |
| **Conventional Commits** | Một định dạng thông điệp commit, ví dụ `fix(parser): handle empty input`. |
| **DCO (Developer Certificate of Origin)** | Lời xác nhận bạn đưa ra bằng cách thêm `Signed-off-by:` vào commit (`git commit -s`). |
| **Default branch** | Branch chính của repository, thường là `main` hoặc `master`, đôi khi là `develop`. |
| **Draft pull request** | Pull request được đánh dấu là chưa sẵn sàng để review. |
| **Fork** | Bản sao của repository người khác, nằm trong tài khoản GitHub của bạn. |
| **Force push** | Ghi đè lịch sử của một branch trên remote. Chỉ dùng `git push --force-with-lease` trên branch của chính bạn. |
| **Help wanted** | Nhãn mà maintainer gắn cho những issue họ muốn nhận sự giúp đỡ từ bên ngoài. Không phải lúc nào cũng là việc nhỏ; nhãn dành cho người mới là điểm khởi đầu dễ hơn. |
| **Issue** | Báo cáo lỗi, đề xuất tính năng hoặc một công việc trong trình theo dõi của dự án. |
| **Linked pull request** | Pull request được liên kết với một issue, thường bằng `Fixes #123`. |
| **Linter** | Công cụ kiểm tra code để tìm lỗi về phong cách và những lỗi có thể xảy ra. |
| **Maintainer** | Người có quyền review và merge các đóng góp. |
| **Merge conflict** | Tình huống branch của bạn và branch đích cùng sửa những dòng giống nhau theo cách khác nhau. |
| **Monorepo** | Một repository duy nhất chứa nhiều package. Thường bạn chỉ cần build và test package mà mình thay đổi. |
| **Pull request (PR)** | Yêu cầu merge branch của bạn vào một branch của repository khác. GitLab gọi là merge request. |
| **Rebase** | Áp dụng lại các commit của bạn lên trên những commit mới hơn để cập nhật branch. |
| **Regression** | Lỗi khiến một chức năng từng chạy tốt bị hỏng. |
| **Repository (repo)** | Toàn bộ tệp và lịch sử đầy đủ của một dự án. |
| **Reproduction (repro)** | Các bước hoặc đoạn code tối giản giúp lỗi xuất hiện một cách ổn định. |
| **Review** | Nhận xét và phê duyệt (hoặc yêu cầu chỉnh sửa) từ maintainer trên một pull request. |
| **Squash** | Gộp nhiều commit thành một, thường thực hiện khi merge. |
| **Stale** | Issue hoặc pull request lâu không có hoạt động; bot có thể đóng nó. |
| **Triage** | Phân loại các issue mới: tái hiện lỗi, gắn nhãn, tìm issue trùng lặp. |
| **Upstream** | Repository gốc mà bạn đã fork. |
