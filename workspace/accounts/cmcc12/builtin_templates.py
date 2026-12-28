import base64
import json

from . import cmcc_crypto

_BLOB_B64 = "eyJ1cmxzIjp7InNlbmRfY29kZSI6Imh0dHBzOi8vY2xpZW50LmFwcC5jb2MuMTAwODYuY24vYml6LW9yYW5nZS9MTi91YW1yYW5kY29kZS9zZW5kTXNnTG9naW5OZXciLCJsb2dpbiI6Imh0dHBzOi8vY2xpZW50LmFwcC5jb2MuMTAwODYuY24vYml6LW9yYW5nZS9MTi91YW1zdGF0ZWxvZ2luL2xvZ2luIiwidGhyZWVfbmV0IjoiaHR0cHM6Ly9jbGllbnQuYXBwLmNvYy4xMDA4Ni5jbi9iaXotb3JhbmdlL0xOL3VhbXRocmVlbmV0d29ya2xvZ2luL2xvZ2luIiwiaDVfdG9rZW4iOiJodHRwczovL3d4LjEwMDg2LmNuL3F3aGRzc28vYXBwVG9rZW5Mb2dpbj9zaWQ9UVdIRFNTT0QyMDI2MTAyOFQxNTE5NDU1NTZEVTEwMjExMjIzMDFIbXB6dG1SMjQyMzM5IiwidXNlcl9pbmZvIjoiaHR0cHM6Ly93eC4xMDA4Ni5jbi9xd2hkaHViL2FwaS9tYXJrL3VzZXIvaW5mbz9fdHJhY2VJZD0xNzkzMTcxOTg3MTg4Xzg2NjQ0NTk0Iiwic3NvX3BhZ2UiOiJodHRwczovL3d4LjEwMDg2LmNuL3F3aGRzc28vbG9naW4/ZGx3bWg9dHJ1ZSZhY3RVcmw9aHR0cHMlM0ElMkYlMkZ3eC4xMDA4Ni5jbiUyRnF3aGRodWIlMkZxd2hkbWFyayUyRjEwMjExMjIzMDElM0ZjaGFubmVsSWQlM0RQMDAwMDAxNTA1MTclMjZ5eCUzRDE1Njk1MTEwMDIifSwiaGVhZGVycyI6eyJzZW5kX2NvZGUiOnsiVXNlci1BZ2VudCI6Im9raHR0cC8zLjE0LjkgQ2hpbmFNb2JpbGUvMTIuNS42IChMaW51eDsgQW5kcm9pZCAxMjsgTTIwMTFLMkMpIiwieC1zaWduIjoiUkVEQUNURUQiLCJ4LXRpbWUiOiIxNzkzMTcxOTU4NzgxIiwieHMiOiJSRURBQ1RFRCIsIngtcWVuIjoiUkVEQUNURUQiLCJ4LW5vbmNlIjoiNjUyODI2ODciLCJ4LXRva2VuIjoiUkVEQUNURUQiLCJDb250ZW50LVR5cGUiOiJhcHBsaWNhdGlvbi9qc29uOyBjaGFyc2V0PXV0Zi04IiwiQ29udGVudC1MZW5ndGgiOiI4NzYiLCJIb3N0IjoiY2xpZW50LmFwcC5jb2MuMTAwODYuY24iLCJDb25uZWN0aW9uIjoiS2VlcC1BbGl2ZSIsIkFjY2VwdC1FbmNvZGluZyI6Imd6aXAifSwibG9naW4iOnsiVXNlci1BZ2VudCI6Im9raHR0cC8zLjE0LjkgQ2hpbmFNb2JpbGUvMTIuNS42IChMaW51eDsgQW5kcm9pZCAxMjsgTTIwMTFLMkMpIiwieC1zaWduIjoiUkVEQUNURUQiLCJ4LXRpbWUiOiIxNzkzMTcxOTU4NzkxIiwieHMiOiJSRURBQ1RFRCIsIngtcWVuIjoiUkVEQUNURUQiLCJ4LW5vbmNlIjoiMTQ5OTYzMjYiLCJ4LXRva2VuIjoiUkVEQUNURUQiLCJDb250ZW50LVR5cGUiOiJhcHBsaWNhdGlvbi9qc29uOyBjaGFyc2V0PXV0Zi04IiwiQ29udGVudC1MZW5ndGgiOiIxMDQ4IiwiSG9zdCI6ImNsaWVudC5hcHAuY29jLjEwMDg2LmNuIiwiQ29ubmVjdGlvbiI6IktlZXAtQWxpdmUiLCJBY2NlcHQtRW5jb2RpbmciOiJnemlwIn0sInRocmVlX25ldCI6eyJVc2VyLUFnZW50Ijoib2todHRwLzMuMTQuOSBDaGluYU1vYmlsZS8xMi41LjYgKExpbnV4OyBBbmRyb2lkIDEyOyBNMjAxMUsyQykiLCJ4LXNpZ24iOiJSRURBQ1RFRCIsIngtdGltZSI6IjE3OTMxNzE5NzQyODAiLCJ4cyI6IlJFREFDVEVEIiwieC1xZW4iOiJSRURBQ1RFRCIsIngtbm9uY2UiOiI4Nzc2ODQzMSIsIngtdG9rZW4iOiJSRURBQ1RFRCIsIkNvbnRlbnQtVHlwZSI6ImFwcGxpY2F0aW9uL2pzb247IGNoYXJzZXQ9dXRmLTgiLCJDb250ZW50LUxlbmd0aCI6IjEzODgiLCJIb3N0IjoiY2xpZW50LmFwcC5jb2MuMTAwODYuY24iLCJDb25uZWN0aW9uIjoiS2VlcC1BbGl2ZSIsIkFjY2VwdC1FbmNvZGluZyI6Imd6aXAifSwiaDVfdG9rZW4iOnsiSG9zdCI6Ind4LjEwMDg2LmNuIiwiQ29ubmVjdGlvbiI6ImtlZXAtYWxpdmUiLCJDb250ZW50LUxlbmd0aCI6Ijg2NiIsInNlYy1jaC11YSI6IlwiTm90IEEoQnJhbmRcIjt2PVwiOTlcIiwgXCJBbmRyb2lkIFdlYlZpZXdcIjt2PVwiMTIxXCIsIFwiQ2hyb21pdW1cIjt2PVwiMTIxXCIiLCJzZWMtY2gtdWEtcGxhdGZvcm0iOiJcIkFuZHJvaWRcIiIsInNlYy1jaC11YS1tb2JpbGUiOiI/MSIsIlVzZXItQWdlbnQiOiJNb3ppbGxhLzUuMCAoTGludXg7IEFuZHJvaWQgMTI7IE0yMDExSzJDIEJ1aWxkL1NLUTEuMjExMDA2LjAwMTsgd3YpIEFwcGxlV2ViS2l0LzUzNy4zNiAoS0hUTUwsIGxpa2UgR2Vja28pIFZlcnNpb24vNC4wIENocm9tZS8xMjEuMC42MTY3LjcxIE1RUUJyb3dzZXIvNi4yIFRCUy8wNDg0MzcgTW9iaWxlIFNhZmFyaS81MzcuMzYgbGVhZGVvbi8xMi41LjYvQ01DQ0lUIiwiQ29udGVudC1UeXBlIjoiYXBwbGljYXRpb24vanNvbjtjaGFyc2V0PVVURi04IiwiQWNjZXB0IjoiKi8qIiwiT3JpZ2luIjoiaHR0cHM6Ly93eC4xMDA4Ni5jbiIsIlgtUmVxdWVzdGVkLVdpdGgiOiJjb20uZ3JlZW5wb2ludC5hbmRyb2lkLm1jMTAwODYuYWN0aXZpdHkiLCJTZWMtRmV0Y2gtU2l0ZSI6InNhbWUtb3JpZ2luIiwiU2VjLUZldGNoLU1vZGUiOiJjb3JzIiwiU2VjLUZldGNoLURlc3QiOiJlbXB0eSIsIlJlZmVyZXIiOiJodHRwczovL3d4LjEwMDg2LmNuL3F3aGRzc28vbG9naW4/ZGx3bWg9dHJ1ZSZhY3RVcmw9aHR0cHMlM0ElMkYlMkZ3eC4xMDA4Ni5jbiUyRnF3aGRodWIlMkZxd2hkbWFyayUyRjEwMjExMjIzMDElM0ZjaGFubmVsSWQlM0RQMDAwMDAxNTA1MTclMjZ5eCUzRDE1Njk1MTEwMDIiLCJBY2NlcHQtRW5jb2RpbmciOiJnemlwLCBkZWZsYXRlLCBiciIsIkFjY2VwdC1MYW5ndWFnZSI6InpoLUNOLHpoO3E9MC45LGVuLVVTO3E9MC44LGVuO3E9MC43IiwiQ29va2llIjoiUkVEQUNURUQifSwidXNlcl9pbmZvIjp7Ikhvc3QiOiJ3eC4xMDA4Ni5jbiIsIkNvbm5lY3Rpb24iOiJrZWVwLWFsaXZlIiwiQ29udGVudC1MZW5ndGgiOiIzNCIsInNlYy1jaC11YSI6IlwiTm90IEEoQnJhbmRcIjt2PVwiOTlcIiwgXCJBbmRyb2lkIFdlYlZpZXdcIjt2PVwiMTIxXCIsIFwiQ2hyb21pdW1cIjt2PVwiMTIxXCIiLCJDb250ZW50LVR5cGUiOiJhcHBsaWNhdGlvbi9qc29uO2NoYXJzZXQ9VVRGLTgiLCJ4LXJlcXVlc3RlZC13aXRoIjoiWE1MSHR0cFJlcXVlc3QiLCJsb2dpbi1jaGVjayI6IjEiLCJzZWMtY2gtdWEtbW9iaWxlIjoiPzEiLCJVc2VyLUFnZW50IjoiTW96aWxsYS81LjAgKExpbnV4OyBBbmRyb2lkIDEyOyBNMjAxMUsyQyBCdWlsZC9TS1ExLjIxMTAwNi4wMDE7IHd2KSBBcHBsZVdlYktpdC81MzcuMzYgKEtIVE1MLCBsaWtlIEdlY2tvKSBWZXJzaW9uLzQuMCBDaHJvbWUvMTIxLjAuNjE2Ny43MSBNUVFCcm93c2VyLzYuMiBUQlMvMDQ4NDM3IE1vYmlsZSBTYWZhcmkvNTM3LjM2IGxlYWRlb24vMTIuNS42L0NNQ0NJVCIsInNlYy1jaC11YS1wbGF0Zm9ybSI6IlwiQW5kcm9pZFwiIiwiQWNjZXB0IjoiKi8qIiwiT3JpZ2luIjoiaHR0cHM6Ly93eC4xMDA4Ni5jbiIsIlNlYy1GZXRjaC1TaXRlIjoic2FtZS1vcmlnaW4iLCJTZWMtRmV0Y2gtTW9kZSI6ImNvcnMiLCJTZWMtRmV0Y2gtRGVzdCI6ImVtcHR5IiwiUmVmZXJlciI6Imh0dHBzOi8vd3guMTAwODYuY24vcXdoZGh1Yi9xd2hkbWFyay8xMDIxMTIyMzAxP2NoYW5uZWxJZD1QMDAwMDAxNTA1MTcmeXg9MTU2OTUxMTAwMiZ0b2tlbj1RV0hEU1NPRDIwMjYxMDI4VDE1MTk0NTU1NkRVMTAyMTEyMjMwMUhtcHp0bVIyNDIzMzkiLCJBY2NlcHQtRW5jb2RpbmciOiJnemlwLCBkZWZsYXRlLCBiciIsIkFjY2VwdC1MYW5ndWFnZSI6InpoLUNOLHpoO3E9MC45LGVuLVVTO3E9MC44LGVuO3E9MC43IiwiQ29va2llIjoiUkVEQUNURUQifSwic3NvX3BhZ2UiOnsiSG9zdCI6Ind4LjEwMDg2LmNuIiwiQ29ubmVjdGlvbiI6ImtlZXAtYWxpdmUiLCJVcGdyYWRlLUluc2VjdXJlLVJlcXVlc3RzIjoiMSIsIlVzZXItQWdlbnQiOiJNb3ppbGxhLzUuMCAoTGludXg7IEFuZHJvaWQgMTI7IE0yMDExSzJDIEJ1aWxkL1NLUTEuMjExMDA2LjAwMTsgd3YpIEFwcGxlV2ViS2l0LzUzNy4zNiAoS0hUTUwsIGxpa2UgR2Vja28pIFZlcnNpb24vNC4wIENocm9tZS8xMjEuMC42MTY3LjcxIE1RUUJyb3dzZXIvNi4yIFRCUy8wNDg0MzcgTW9iaWxlIFNhZmFyaS81MzcuMzYgbGVhZGVvbi8xMi41LjYvQ01DQ0lUIiwiQWNjZXB0IjoidGV4dC9odG1sLGFwcGxpY2F0aW9uL3hodG1sK3htbCxhcHBsaWNhdGlvbi94bWw7cT0wLjksaW1hZ2Uvd3hwaWMsaW1hZ2Uvc2hhcnBwLGltYWdlL2FwbmcsaW1hZ2UvdHBnLGltYWdlL2F2aWYsaW1hZ2Uvd2VicCxpbWFnZS9hcG5nLCovKjtxPTAuOCxhcHBsaWNhdGlvbi9zaWduZWQtZXhjaGFuZ2U7dj1iMztxPTAuNyIsIlgtUmVxdWVzdGVkLVdpdGgiOiJjb20uZ3JlZW5wb2ludC5hbmRyb2lkLm1jMTAwODYuYWN0aXZpdHkiLCJTZWMtRmV0Y2gtU2l0ZSI6Im5vbmUiLCJTZWMtRmV0Y2gtTW9kZSI6Im5hdmlnYXRlIiwiU2VjLUZldGNoLVVzZXIiOiI/MSIsIlNlYy1GZXRjaC1EZXN0IjoiZG9jdW1lbnQiLCJzZWMtY2gtdWEiOiJcIk5vdCBBKEJyYW5kXCI7dj1cIjk5XCIsIFwiQW5kcm9pZCBXZWJWaWV3XCI7dj1cIjEyMVwiLCBcIkNocm9taXVtXCI7dj1cIjEyMVwiIiwic2VjLWNoLXVhLW1vYmlsZSI6Ij8xIiwic2VjLWNoLXVhLXBsYXRmb3JtIjoiXCJBbmRyb2lkXCIiLCJBY2NlcHQtRW5jb2RpbmciOiJnemlwLCBkZWZsYXRlLCBiciIsIkFjY2VwdC1MYW5ndWFnZSI6InpoLUNOLHpoO3E9MC45LGVuLVVTO3E9MC44LGVuO3E9MC43IiwiQ29va2llIjoiUkVEQUNURUQifX0sImNvb2tpZXMiOnsiaDVfdG9rZW4iOnsicXdoZF9jZW50ZXJfcm91dGVyIjoiUkVEQUNURUQiLCJ5eCI6IlJFREFDVEVEIn0sInVzZXJfaW5mbyI6eyJxd2hkX2NlbnRlcl9yb3V0ZXIiOiJSRURBQ1RFRCIsInl4IjoiUkVEQUNURUQiLCJRV0hEX1NFU1NJT05fVE9LRU4iOiJSRURBQ1RFRCJ9LCJzc29fcGFnZSI6eyJxd2hkX2NlbnRlcl9yb3V0ZXIiOiJSRURBQ1RFRCIsInl4IjoiUkVEQUNURUQifX0sImJvZGllcyI6eyJzZW5kX2NvZGUiOnsiYWsiOiJGNEFBMzRCODk1MTNGMEQwODdDQTBFRjExQTMyNzc0NjlEQzc0OTA1IiwiY2lkIjoiQWMzZWxBUDhaY2pUUVVsZ0o1Q1ZGLytBM1hPSTdmd3kxSEVqRlJOT3RCRWRqYmNOZVo1eUFaU0hGT3dBbEFaaGN1SFUyTEU2cWpRODFWSXRqblBhSkE9PSIsImNpdHkiOiIwODUyIiwiY3RpZCI6IkFjM2VsQVA4WmNqVFFVbGdKNUNWRi8rQTNYT0k3Znd5MUhFakZSTk90QkVkamJjTmVaNXlBWlNIRk93QWxBWmhjdUhVMkxFNnFqUTgxVkl0am5QYUpBPT0iLCJjdiI6IjEyLjUuNiIsImVuIjoiMCIsImltZWkiOiJvYWlkOjk4NjM1YzZiMTg3MDU2YmUiLCJudCI6IjMiLCJwYWNrYWdlTmFtZSI6ImNvbS5ncmVlbnBvaW50LmFuZHJvaWQubWMxMDA4Ni5hY3Rpdml0eSIsInByb3YiOiI4NTEiLCJyZXFCb2R5Ijp7ImNlbGxOdW0iOiIxODg4ODg4ODg4OCIsImNoYW5uZWxJZCI6IjEiLCJwYWdlVXJsIjoiQ1QwMDAzMyJ9LCJzYiI6IlhpYW9taSIsInNuIjoiTTIwMTFLMkMiLCJzcCI6IjEwODB4MjI1NSIsInN0IjoiMSIsInN2IjoiMTIiLCJ0IjoiIiwidGVsIjoiOTk5OTk5OTk5OTkiLCJ4YyI6IkEyMzIwIiwieGsiOiJSRURBQ1RFRCJ9LCJsb2dpbiI6eyJhayI6IkY0QUEzNEI4OTUxM0YwRDA4N0NBMEVGMTFBMzI3NzQ2OURDNzQ5MDUiLCJjaWQiOiJBYzNlbEFQOFpjalRRVWxnSjVDVkYvK0EzWE9JN2Z3eTFIRWpGUk5PdEJFZGpiY05lWjV5QVpTSEZPd0FsQVpoY3VIVTJMRTZxalE4MVZJdGpuUGFKQT09IiwiY2l0eSI6IjA4NTIiLCJjdGlkIjoiQWMzZWxBUDhaY2pUUVVsZ0o1Q1ZGLytBM1hPSTdmd3kxSEVqRlJOT3RCRWRqYmNOZVo1eUFaU0hGT3dBbEFaaGN1SFUyTEU2cWpRODFWSXRqblBhSkE9PSIsImN2IjoiMTIuNS42IiwiZW4iOiIwIiwiaW1laSI6Im9haWQ6OTg2MzVjNmIxODcwNTZiZSIsIm50IjoiMyIsInBhY2thZ2VOYW1lIjoiY29tLmdyZWVucG9pbnQuYW5kcm9pZC5tYzEwMDg2LmFjdGl2aXR5IiwicHJvdiI6Ijg1MSIsInJlcUJvZHkiOnsiY2VsbE51bSI6IlJFREFDVEVEIn0sInNiIjoiWGlhb21pIiwic24iOiJNMjAxMUsyQyIsInNwIjoiMTA4MHgyMjU1Iiwic3QiOiIxIiwic3YiOiIxMiIsInQiOiIiLCJ0ZWwiOiI5OTk5OTk5OTk5OSIsInhjIjoiQTIzMjAiLCJ4ayI6IlJFREFDVEVEIn0sInRocmVlX25ldCI6eyJhayI6IkY0QUEzNEI4OTUxM0YwRDA4N0NBMEVGMTFBMzI3NzQ2OURDNzQ5MDUiLCJhcHBLZXkiOiIwMDAwMDE1OSIsImJhc2VGcmFtZVZlcnNpb24iOiIwLjAuMSIsImNpZCI6IkFjM2VsQVA4WmNqVFFVbGdKNUNWRi8rQTNYT0k3Znd5MUhFakZSTk90QkVkamJjTmVaNXlBWlNIRk93QWxBWmhjdUhVMkxFNnFqUTgxVkl0am5QYUpBPT0iLCJjaXR5IjoiMDg1MiIsImNvbXBvbmVudElEIjoiQkkyMDIxU0EwMDAwNTUiLCJjb21wb25lbnRWZXJzaW9uIjoiMi4wLjAiLCJjdGlkIjoiQWMzZWxBUDhaY2pUUVVsZ0o1Q1ZGLytBM1hPSTdmd3kxSEVqRlJOT3RCRWRqYmNOZVo1eUFaU0hGT3dBbEFaaGN1SFUyTEU2cWpRODFWSXRqblBhSkE9PSIsImN2IjoiMTIuNS42IiwiZW4iOiIwIiwiaW1laSI6Im9haWQ6OTg2MzVjNmIxODcwNTZiZSIsIm50IjoiMyIsInBhY2thZ2VOYW1lIjoiY29tLmdyZWVucG9pbnQuYW5kcm9pZC5tYzEwMDg2LmFjdGl2aXR5IiwicHJvdiI6Ijg1MSIsInJlcUJvZHkiOnsiY2VsbE51bSI6IlJFREFDVEVEIiwiY2hhbm5lbElkIjoiMSIsImRldlRva2VuIjoiUkVEQUNURUQiLCJpbWVpIjoib2FpZDo5ODYzNWM2YjE4NzA1NmJlIiwicGFnZVVybCI6IkNUMDAwMzMiLCJzZW5kU21zRmxhZyI6IjAiLCJ2ZXJpZnlDb2RlIjoiMTE4NjEyIn0sInNiIjoiWGlhb21pIiwic24iOiJNMjAxMUsyQyIsInNwIjoiMTA4MHgyMjU1Iiwic3QiOiIxIiwic3YiOiIxMiIsInQiOiIiLCJ0ZWwiOiI5OTk5OTk5OTk5OSIsInhjIjoiQTIzMjAiLCJ4ayI6IlJFREFDVEVEIn0sImg1X3Rva2VuIjp7Imp3dFRva2VuIjoiUkVEQUNURUQiLCJ0b2tlbiI6IlJFREFDVEVEIiwicHJvdmluY2VDb2RlIjoiODUxIiwiY2l0eUNvZGUiOiIwODUyIiwidXNlckNoZWNrSWQiOiJSRURBQ1RFRCIsImNhcnJpZXJPcGVyYXRvciI6IjAwMiIsImFwcFZlcnNpb25Db2RlIjoiMTIuNS42IiwidG9vayI6MjA0fSwidXNlcl9pbmZvIjp7ImFwcFZlcnNpb24iOiIiLCJtaW5pVmVyc2lvbiI6IiJ9fSwieGsiOiJSRURBQ1RFRCJ9"

_BUILTIN = json.loads(base64.b64decode(_BLOB_B64))
XK = _BUILTIN.get('xk')
URLS = _BUILTIN['urls']
HEADERS = _BUILTIN.get('headers', {})
COOKIES = _BUILTIN.get('cookies', {})
BODIES = _BUILTIN.get('bodies', {})


def _patch_missing_login_fields():
    tn = BODIES.get('three_net') or {}
    lg = BODIES.get('login')
    if not isinstance(lg, dict) or not isinstance(tn, dict):
        return []
    patched = []
    for k in ('appKey', 'baseFrameVersion', 'componentID', 'componentVersion'):
        if k not in lg and k in tn:
            lg[k] = tn[k]
            patched.append(k)
    return patched


PATCHED_LOGIN_FIELDS = _patch_missing_login_fields()


def _clone(name):
    return json.loads(json.dumps(BODIES[name]))


def apply_identity(body, ident=None):
    if not ident:
        return body
    for k in ('xk', 'ak', 'cv'):
        v = ident.get(k)
        if v:
            body[k] = v
    return body


def _sign(url_key, body, xk=None):
    key = str(xk or XK or '')
    if key:
        body['xk'] = key
    url = URLS[url_key]
    headers, payload, body_json = cmcc_crypto.build_signed(url, body, key)
    return url, headers, payload, body_json


def build_send_code(phone, xk=None, ident=None):
    body = _clone('send_code')
    body['reqBody']['cellNum'] = phone
    apply_identity(body, ident)
    return _sign('send_code', body, xk)


def build_login(phone, code, put_code='t', xk=None, ident=None):
    body = _clone('login')
    cell, _ = cmcc_crypto.cell_num(phone)
    body['reqBody']['cellNum'] = cell
    if put_code == 't':
        body['t'] = code
    elif put_code == 'reqBody.t':
        body['reqBody']['t'] = code
    elif put_code == 'reqBody.verifyCode':
        body['reqBody']['verifyCode'] = code
    else:
        body['reqBody']['randCode'] = code
    apply_identity(body, ident)
    return _sign('login', body, xk)


def build_three_net(phone, code, dev_token=None, xk=None, ident=None):
    body = _clone('three_net')
    cell, _ = cmcc_crypto.cell_num(phone)
    body['reqBody']['cellNum'] = cell
    body['reqBody']['verifyCode'] = code
    if dev_token:
        body['reqBody']['devToken'] = dev_token
    apply_identity(body, ident)
    body['tel'] = phone
    return _sign('three_net', body, xk)


def h5_token_payload(session_token, jwt_token=None, phone=None):
    body = _clone('h5_token')
    if session_token:
        body['token'] = session_token
    if jwt_token:
        body['jwtToken'] = jwt_token
    elif 'jwtToken' in body:
        body['jwtToken'] = None
    if phone:
        try:
            body['userCheckId'] = '%x' % int(phone)
        except Exception:
            pass
    return body


def user_info_payload():
    return _clone('user_info')


def user_info_meta():
    return URLS.get('user_info'), HEADERS.get('user_info', {}), COOKIES.get('user_info', {})


def h5_token_meta():
    return URLS.get('h5_token'), HEADERS.get('h5_token', {}), COOKIES.get('h5_token', {})


def sso_page_meta():
    return URLS.get('sso_page'), HEADERS.get('sso_page', {}), COOKIES.get('sso_page', {})


def summary():
    return {
        'xk_set': bool(XK),
        'endpoints': {k: v for k, v in URLS.items()},
        'note': ('内置报文模板：启动无需任何抓包文件；'
                 '加密通道 x-token / x-sign 由内置 xk 推导，请求体由内置 KEY_14 加密。'),
    }

