# 5. Pull request đầu tiên, từng bước một

Đây là toàn bộ quy trình, từ fork đến lúc mở pull request. Thay `OWNER/REPO` bằng tên dự án và `your-username` bằng tên người dùng GitHub của bạn.

## 1. Fork và clone

**Fork** là bản sao repository của riêng bạn trên GitHub. Bạn đẩy thay đổi lên fork, rồi đề nghị dự án gốc (gọi là **upstream**) nhận các thay đổi đó.

```bash
gh repo fork OWNER/REPO --clone
cd REPO
git remote -v
# origin    https://github.com/your-username/REPO.git  (fork của bạn)
# upstream  https://github.com/OWNER/REPO.git          (repository gốc)
```

Nếu không dùng GitHub CLI: nhấn **Fork** trên trang repository, rồi chạy:

```bash
git clone https://github.com/your-username/REPO.git
cd REPO
git remote add upstream https://github.com/OWNER/REPO.git
```

> Repository lớn? `git clone --filter=blob:none URL` chỉ tải nội dung tệp khi cần, nên nhanh hơn nhiều.

## 2. Tạo branch

Đừng làm việc trực tiếp trên branch mặc định của fork. Hãy bắt đầu mỗi thay đổi từ code mới nhất của upstream:

```bash
git fetch upstream
git switch -c fix-empty-username upstream/main   # dùng tên branch mặc định của dự án
```

Đặt tên branch theo thay đổi, chẳng hạn `fix-empty-username` hoặc `docs-install-windows`.

## 3. Build và chạy test trước khi sửa bất cứ thứ gì

Làm theo `CONTRIBUTING.md` hoặc `DEVELOPMENT.md` của dự án. [Hướng dẫn nhanh theo ngôn ngữ](../../languages/README.md) có các lệnh thường dùng. Hãy chạy test trên code chưa chỉnh sửa trước:

- Nếu test chạy qua, bạn đã có một baseline hoạt động.
- Nếu có test thất bại từ trước, hãy ghi lại test nào. Lỗi đó không phải do bạn gây ra; nếu liên quan, hãy đề cập trong pull request.

## 4. Tái hiện vấn đề

Trước khi sửa, hãy chứng minh lỗi xảy ra trên máy bạn bằng các bước trong issue. Ghi lại điều gì đang xảy ra và đáng lẽ phải xảy ra thế nào. Nếu không tái hiện được, hãy nêu rõ điều đó trong issue, kèm phiên bản và môi trường của bạn, thay vì đoán cách sửa.

## 5. Viết test thất bại

Tìm tệp test cho phần code bạn định sửa và thêm một test cho thấy lỗi. Chạy test và xác nhận nó thất bại. Như vậy, bạn và reviewer biết test thực sự bao phủ lỗi đó.

Không phải thay đổi nào cũng cần test (chẳng hạn sửa tài liệu), nhưng bug fix gần như luôn cần. Nhiều dự án sẽ không merge bản sửa nếu thiếu test.

## 6. Thay đổi nhỏ nhất để sửa lỗi

- Chỉ sửa những gì issue yêu cầu. Đừng tiện tay refactor, đổi tên hoặc định dạng lại phần không liên quan: những việc đó khiến pull request khó review hơn.
- Làm theo phong cách của code xung quanh, kể cả khi bạn thường viết theo cách khác.
- Chạy lại test ở bước 5. Lần này test cần chạy qua.

## 7. Chạy đầy đủ các bước kiểm tra trên máy

Chạy những gì CI của dự án chạy, ít nhất là cho phần bạn đã thay đổi:

- bộ test (hoặc phần có liên quan)
- formatter (ví dụ `prettier`, `black`/`ruff format`, `cargo fmt`, `gofmt`)
- linter (ví dụ `eslint`, `ruff`, `clippy`, `go vet`)
- kiểm tra kiểu dữ liệu nếu dự án có dùng (`tsc`, `mypy`)

Một số dự án còn yêu cầu mục changelog hoặc tệp "changeset". Hãy xem hướng dẫn đóng góp của dự án.

## 8. Commit

```bash
git add path/to/changed/files
git commit
```

Viết thông điệp rõ ràng. Hãy theo quy ước của dự án (xem `git log --oneline -20`). Một mẫu thường dùng:

```text
parser: handle empty username in login prompt

An empty username made the prompt loop forever because validation
rejected it without telling the user. Show the validation error and
ask again instead.

Fixes #1234
```

- Dòng đầu: tóm tắt ngắn, thường có tiền tố chỉ khu vực hoặc kiểu [Conventional Commits](https://www.conventionalcommits.org) như `fix:` hay `docs:`.
- Nội dung bên dưới: lỗi là gì và vì sao thay đổi này sửa được lỗi đó.
- `Fixes #1234` tự động đóng issue khi pull request được merge.
- Nếu dự án yêu cầu DCO sign-off, dùng `git commit -s` (xem [chương 6](../06-rules-before-you-start.md)).

## 9. Push và mở pull request

```bash
git push -u origin fix-empty-username
gh pr create --repo OWNER/REPO --fill   # hoặc mở liên kết lệnh in ra trong trình duyệt
```

Hãy điền pull request template của dự án nếu có. [Chương 7](../07-communication.md) nói về cách viết mô tả tốt. Tóm lại: vấn đề là gì, bạn đã thay đổi những gì và bạn đã kiểm tra ra sao, cùng issue mà pull request này xử lý.

## 10. Cập nhật branch

Nếu upstream có thay đổi trước khi pull request được merge và phát sinh xung đột, hãy cập nhật branch:

```bash
git fetch upstream
git rebase upstream/main
# xử lý xung đột, rồi chạy: git add <files> && git rebase --continue
git push --force-with-lease
```

`--force-with-lease` là cách an toàn để cập nhật branch đã viết lại lịch sử: lệnh sẽ từ chối ghi đè commit mà bạn chưa có trên máy. Một số dự án thích merge `upstream/main` vào branch thay vì rebase; hãy làm theo hướng dẫn của họ.

## Sửa tài liệu nhỏ mà không dùng Git

Với lỗi chính tả hoặc liên kết hỏng, bạn có thể bỏ qua bước clone và sửa ngay trên trình duyệt:

1. Mở tệp trên GitHub trong repository gốc rồi nhấn biểu tượng bút chì. Nếu bạn không thể push lên đó, GitHub sẽ fork repository giúp bạn.
2. Sửa nội dung và kiểm tra tab Preview.
3. Nhấn "Commit changes...", chọn "Create a new branch" và đặt tên ngắn, chẳng hạn `fix-readme-typo`.
4. Nhấn "Propose changes", rồi "Create pull request" và điền template.

Cách này chỉ phù hợp với thay đổi văn bản nhỏ. Việc nào cần build hoặc test thì nên làm theo các bước ở trên để bạn có thể chạy kiểm tra trước khi push.

## Checklist

- [ ] Tôi đã tạo branch từ branch mặc định mới nhất của upstream.
- [ ] Test đã chạy qua trước khi sửa (hoặc tôi đã ghi lại những lỗi có sẵn).
- [ ] Tôi đã tái hiện lỗi và viết test thất bại để kiểm tra nó.
- [ ] Diff chỉ chứa những thay đổi cần thiết cho issue này.
- [ ] Test, formatter và linter chạy qua trên máy tôi.
- [ ] Thông điệp commit theo quy ước của dự án và có nhắc đến issue.
- [ ] Pull request template đã được điền.

Tiếp theo: [Những quy định cần kiểm tra trước khi bắt đầu](../06-rules-before-you-start.md) (English)
