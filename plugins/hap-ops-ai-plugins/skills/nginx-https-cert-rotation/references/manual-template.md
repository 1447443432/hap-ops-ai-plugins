# <参考指南名称>

> 本手册用于 HAP 私有部署前置 Nginx 的 HTTPS 证书更换，按“目的 → 命令 → 正常结果 → 出错处理”编写，Linux 初学者也可以照着做。

> ⚠️ 重要：所有命令默认直接由 root 用户执行。先确认路径再复制命令；/data/mdtemp/ 下的文件名只是上传示例。nginx -t 检查失败时，停在当前步骤，不要重载或重启 Nginx。

## 1. 参数摘要

| 参数 | 值 | 来源或说明 |
| --- | --- | --- |
| Nginx 可执行文件 | /usr/local/nginx/sbin/nginx | 🟨 待确认 |
| Nginx 业务配置文件 | /usr/local/nginx/conf/conf.d/hap.conf | 🟨 待确认 |
| 证书目标路径 | <ssl_certificate> | 🟥 缺失 |
| 私钥目标路径 | <ssl_certificate_key> | 🟥 缺失 |
| 新证书来源 | /data/mdtemp/new-certificate.crt | 🟨 待确认 |
| 新私钥来源 | /data/mdtemp/new-private-key.key | 🟨 待确认 |
| 访问域名 | <待补充域名> | 🟨 待确认 |
| HTTPS 外部访问端口 | 443 | 🟨 待确认（没有完整 HTTPS URL 或显式端口时，按默认值处理） |

状态图例：🟩 已确认（用户明确提供）；🟨 待确认（默认值、示例或需要现场核验）；🟥 缺失（不能据此生成精确替换命令）。

目录就是文件夹；绝对路径就是从 / 开始的完整文件位置；备份就是先复制一份旧文件。

> ⚠️ **换证前确认 TLS 终止点。** 如果用户访问时由 CDN、WAF、负载均衡器或 Ingress 提供 HTTPS 证书，请在对应入口更新证书。同一入口由多台 Nginx 提供服务时，请逐节点换证并验证每个节点返回的证书。

### 多个入口使用不同证书或私钥时

每个入口单独建立醒目的 Markdown 二级标题（`##`），标题使用对应的访问 URL origin（例如 `https://example.com:8443`）。每个分支从参数摘要开始，独立完成活动配置确认、备份、证书与私钥校验、替换、`nginx -t`、重载、入口验证和回滚。即使共用同一个 Nginx，也不能把分支步骤合并。

每个分支各自使用一张参数摘要表，不能把不同分支的值横向排进同一张宽表。用户提供或已从活动配置确认的所有文件路径，在表格、说明、命令和结果中都写完整绝对路径，不缩写为文件名。每个分支的命令只操作该分支对应的配置、证书和私钥。

### 多入口共用同一证书时

仅在用户明确提供多个访问入口，且它们声明共用同一证书和同一把私钥内容时保留本节。先用第 1 步确认活动配置；确认后，证书和私钥作为同一对逻辑文件只做一次来源校验，证书只备份、替换和回滚一次；如果同一把私钥落在多个不同目标路径，旧文件分别备份、同一新来源分别落到各路径；全部文件处理完成后只执行一次 `nginx -t` 和一次重载。

| 访问入口 | 配置文件 | 证书目标路径 | 私钥目标路径 | 证书身份/SNI |
| --- | --- | --- | --- | --- |
| <域名入口> | <配置文件 1> | <共享证书路径> | <私钥路径 1> | <证书域名> |
| <第二个入口> | <配置文件 2> | <共享证书路径> | <私钥路径 2> | <证书域名> |

> ⚠️ 证书目标路径相同且用户明确说明私钥内容相同，可以合并为一套“共享证书/私钥内容”流程；私钥目标路径不同，仍要分别备份和写回各自路径。若公钥摘要核验不一致，立即停止合并。入口仍需分别验证；IP 入口优先使用证书域名配合 `curl --resolve` 验证。

## 2. 第 1 步：确认活动配置

**目的：** 找到 Nginx 当前真正使用的证书和私钥，避免改错文件。

**执行：**

~~~bash
/usr/local/nginx/sbin/nginx -T 2>&1 | grep -nE 'ssl_certificate(_key)?|server_name|listen[[:space:]].*ssl'
grep -nE 'include|ssl_certificate(_key)?|server_name|listen[[:space:]].*ssl' /usr/local/nginx/conf/conf.d/hap.conf
~~~

**正常结果：** 能看到 HTTPS 配置，并且证书、私钥路径与参数摘要一致。

Nginx 本地监听端口在此处根据生效的 `listen` 指令现场核对。直连源站时使用该端口，外部验证沿用用户访问地址的 HTTPS 端口。

**多个入口时：** 逐个检查每份候选配置文件，并确认它们是否指向同一份证书，以及私钥的公钥摘要是否相同。证书的备份和替换只执行一次；同一把私钥的多个目标路径分别写回；全部文件处理完成后，`nginx -t` 和重载只执行一次。

**出错处理：** ⚠️ 如果没有看到目标路径，不要替换文件。先检查主配置引用了哪些文件：

~~~bash
grep -nE '^[[:space:]]*include[[:space:]]+' /usr/local/nginx/conf/nginx.conf
~~~

沿着 include 找到真正的配置后再继续。conf.d 下的业务配置文件不要直接当作 Nginx 主配置文件。

## 3. 第 2 步：备份旧文件

**目的：** 出问题时可以恢复旧证书和私钥。共用同一证书时，证书只备份一次；每个不同私钥目标各备份一次。

先执行并记下显示的数字，例如 20260828103000：

~~~bash
date '+%Y%m%d%H%M%S'
~~~

把下面的 YYYYMMDDHHMMSS 换成刚才的数字，两条命令使用同一个数字：

~~~bash
cp -p -- <ssl_certificate> <ssl_certificate>.YYYYMMDDHHMMSS.bak
cp -p -- <ssl_certificate_key> <ssl_certificate_key>.YYYYMMDDHHMMSS.bak
ls -l -- <ssl_certificate>.YYYYMMDDHHMMSS.bak <ssl_certificate_key>.YYYYMMDDHHMMSS.bak
~~~

多个入口共用同一证书和同一把私钥、但私钥路径不同时，证书的 `cp` 只保留一条；每个不同私钥路径都单独执行一组 `cp -p` 和 `ls -l`，因为每个路径都需要可独立回滚。

**正常结果：** 能看到两个 .bak 文件，大小不是 0。

**出错处理：** ⚠️ 任一命令报错，就停在这里，先检查路径、磁盘空间或权限。

## 4. 第 3 步：确认新文件

**目的：** 确认新证书和新私钥已经在服务器上。没有提供上传源时，下面是上传到 /data/mdtemp/ 的示例。

~~~bash
ls -l -- /data/mdtemp/new-certificate.crt /data/mdtemp/new-private-key.key
~~~

**正常结果：** 能看到两个文件，大小大于 0。实际文件名不同，就把后续命令中的示例路径换成真实绝对路径。

**出错处理：** ⚠️ 找不到文件时不要继续，先上传文件或确认目录和文件名。

## 5. 第 4 步：检查证书和私钥

**目的：** 确认域名、有效期正确，并确认新证书和同一把新私钥是一对。

查看证书信息：

~~~bash
openssl x509 -in /data/mdtemp/new-certificate.crt -noout -subject -issuer -dates -ext subjectAltName
~~~

如果提示不认识 -ext，改用：

~~~bash
openssl x509 -in /data/mdtemp/new-certificate.crt -noout -text
~~~

比较公钥摘要：

~~~bash
openssl x509 -in /data/mdtemp/new-certificate.crt -pubkey -noout | openssl pkey -pubin -outform DER | sha256sum
openssl pkey -in /data/mdtemp/new-private-key.key -pubout -outform DER | sha256sum
~~~

多个入口共用同一证书和同一把私钥时，使用一个新私钥来源做公钥摘要匹配；如果该私钥来源要写入多个目标路径，目标文件的公钥摘要应与它相同。不要因为目标路径有多个就准备不同私钥来源，除非现场核验明确表明它们不是同一把私钥。

**正常结果：** 域名和有效期符合预期，最后两行摘要完全相同。

**出错处理：** ⚠️ 域名不对、证书过期、摘要不一致或私钥无法读取时，停在这里，不要覆盖旧文件。加密私钥提示口令时只在终端输入，不要写入手册。

## 6. 第 5 步：准备临时文件并替换

**目的：** 先复制、再替换，减少直接覆盖出错的风险。共用同一证书和私钥内容时，证书临时文件只做一次；同一新私钥来源分别复制到不同私钥目标的临时文件。

把 YYYYMMDDHHMMSS 换成第 3 步的同一个数字：

~~~bash
cp -p -- /data/mdtemp/new-certificate.crt <ssl_certificate>.tmp.YYYYMMDDHHMMSS
cp -p -- /data/mdtemp/new-private-key.key <ssl_certificate_key>.tmp.YYYYMMDDHHMMSS
chown --reference=<ssl_certificate> <ssl_certificate>.tmp.YYYYMMDDHHMMSS
chown --reference=<ssl_certificate_key> <ssl_certificate_key>.tmp.YYYYMMDDHHMMSS
chmod --reference=<ssl_certificate> <ssl_certificate>.tmp.YYYYMMDDHHMMSS
chmod --reference=<ssl_certificate_key> <ssl_certificate_key>.tmp.YYYYMMDDHHMMSS
ls -l -- <ssl_certificate>.tmp.YYYYMMDDHHMMSS <ssl_certificate_key>.tmp.YYYYMMDDHHMMSS
~~~

**正常结果：** 能看到两个临时文件，命令没有报错。

确认第 4 步检查通过后，再执行替换：

~~~bash
mv -f -- <ssl_certificate>.tmp.YYYYMMDDHHMMSS <ssl_certificate>
mv -f -- <ssl_certificate_key>.tmp.YYYYMMDDHHMMSS <ssl_certificate_key>
~~~

多个入口共用同一证书和私钥内容时，不要再次复制或移动证书文件；逐个完成同一私钥来源到各私钥目标的临时文件替换后，再进入下一步。

**出错处理：** ⚠️ 复制、权限处理或替换失败时，不要重载，先检查路径和权限。

## 7. 第 6 步：检查 Nginx 配置

**目的：** 确认 Nginx 能读取新证书和完整配置。

~~~bash
/usr/local/nginx/sbin/nginx -t
~~~

**正常结果：** 看到 syntax is ok 和 test is successful。

**出错处理：** ⚠️ 看到 test failed 或其他错误时，停在这里，不能重载或重启；先按报错修复，再重新检查。

## 8. 第 7 步：重载 Nginx

**目的：** 让 Nginx 重新读取新证书。旧部署可能没有 systemd，默认使用 Nginx 二进制平滑重载。

默认方式：

~~~bash
/usr/local/nginx/sbin/nginx -s reload
~~~

只有确认服务器存在 nginx.service 时，才可以二选一使用完整重启：

~~~bash
systemctl restart nginx
~~~

**正常结果：** 默认重载命令没有报错；有些版本会显示 signal process started。

**出错处理：** ⚠️ 两种方式只选一种，不要连续执行。systemctl 不可用时，使用第一种方式。

## 9. 第 8 步：验证并回滚

### 验证 HTTPS

**目的：** 确认用户实际访问到新证书。

有完整 HTTPS URL 时，外部验证沿用用户提供的访问地址。`https://域名/` 的外部端口为 443，标为 🟩 已确认。URL 明确写了 `:8443` 时，验证命令使用 8443。只有未提供 scheme 和端口时才按 443 默认值处理，并标为 🟨 待确认。

~~~bash
curl -Iv <用户提供的完整HTTPS访问地址>
openssl s_client -connect <实际域名>:<外部HTTPS端口> -servername <实际域名> </dev/null 2>/dev/null | openssl x509 -noout -subject -issuer -dates
~~~

**正常结果：** 浏览器没有证书警告，域名匹配，有效期已更新，业务页面可以打开。

**出错处理：** ⚠️ 没有域名时先标记待确认；如果仍返回旧证书，检查 CDN、WAF、SLB、Ingress 或其他 Nginx 节点。

多个入口共用同一证书和私钥内容时，每个入口分别验证一次，但不要重复备份、替换证书或重载。若第二个入口是 IP，而证书只签发给域名，请使用证书域名配合 `curl --resolve` 定向到该 IP；直接访问 IP 出现名称不匹配不等于证书替换失败。

IP 入口示例（证书签发给域名时）：

~~~bash
curl -Iv --resolve <证书域名>:<实际HTTPS端口>:<IP地址> https://<证书域名>:<实际HTTPS端口>/
openssl s_client -connect <IP地址>:<实际HTTPS端口> -servername <证书域名> </dev/null 2>/dev/null | openssl x509 -noout -subject -issuer -dates
~~~

### 回滚

如果检查、重载或访问失败，把 YYYYMMDDHHMMSS 换成备份时的数字：

~~~bash
cp -p -- <ssl_certificate>.YYYYMMDDHHMMSS.bak <ssl_certificate>
cp -p -- <ssl_certificate_key>.YYYYMMDDHHMMSS.bak <ssl_certificate_key>
/usr/local/nginx/sbin/nginx -t
/usr/local/nginx/sbin/nginx -s reload
~~~

多个入口共用同一证书和私钥内容时，证书回滚只执行一次；同一私钥的不同目标路径分别执行自己的备份恢复命令，然后统一执行一次 `nginx -t` 和一次重载。

**正常结果：** nginx -t 成功后，旧证书恢复。

**出错处理：** ⚠️ 回滚后的 nginx -t 仍失败时，不要反复重启；保留报错并检查备份路径、权限和主配置。

## 如果遇到问题

| 现象 | 可能原因 | 核对项 |
| --- | --- | --- |
| 找不到证书配置 | 查错 Nginx 实例或主配置，或业务配置未被加载。 | 根据主进程启动参数重查 `nginx -T`，沿配置文件标记追踪 `include`。 |
| 证书和私钥不匹配 | 选错私钥、混用不同批次的文件，或证书链第一张是中间证书。 | 核对文件来源，重新比较公钥摘要。 |
| Nginx 无法读取私钥 | 私钥或父目录权限不符、格式错误，或加密私钥缺少口令配置。 | 检查实际私钥路径的属主、权限与格式，再按 `nginx -t` 的报错定位。 |
| 证书过期或尚未生效 | 上传了旧证书、新证书尚未生效，或客户端时钟有偏差。 | 核对服务端实际返回的证书、有效期和客户端时间。 |
| 浏览器提示链不完整 | 缺少中间证书、证书链顺序有误，或外部入口提供另一份证书链。 | 核对实际证书文件的证书顺序，并查看外部返回的证书链。 |
| 重载失败 | Nginx 使用的配置、前缀或 PID 指向别的实例，或主进程无法应用新配置。 | 核对主进程及启动参数，重新检查配置和错误日志。 |
| 重载后外部仍返回旧证书 | 上游 TLS 入口仍用旧证书、部分 Nginx 节点未换证、新配置未生效，或请求连到其他地址及命中错误的 SNI。 | 带正确域名和 SNI 从外部和各源站验证证书指纹。若源站也返回旧证书，核对实际 `server` 块、重载目标实例和错误日志。 |

## 参考文档

- [如何配置代理 | HAP 私有部署](https://docs-pd.mingdao.com/hap/deployment/proxy/nginx_default/)
- [HTTPS | HAP 私有部署](https://docs-pd.mingdao.com/hap/deployment/proxy/https/)
