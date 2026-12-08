# 部署说明（仓库建好后一条命令完成）

仓库 `laydr3am37/mr7-dashboard` 建好后，在此目录执行：

```bash
git remote add origin https://github.com/laydr3am37/mr7-dashboard.git 2>/dev/null || true
git push -u origin main
gh api -X POST /repos/laydr3am37/mr7-dashboard/pages -f "source[branch]=main" -f "source[path]=/"
gh api /repos/laydr3am37/mr7-dashboard/pages --jq '.status,.html_url'
```

线上地址：https://laydr3am37.github.io/mr7-dashboard/

## GitHub App 需要的权限（在仓库创建处勾选）

- 建仓这一动作需要 App 具备账号级 **Administration: Read and write**（或用户在网页/客户端手动建空仓）
- 开启 Pages 需要 App 具备仓库级 **Pages: Read and write**
- 仓库要给 App 授权（Settings → GitHub Apps → Pickle → Repository access 勾选 mr7-dashboard）
