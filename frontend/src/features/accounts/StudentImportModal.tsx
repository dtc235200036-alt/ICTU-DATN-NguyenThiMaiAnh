import { useState } from 'react'
import { App as AntApp, Alert, Button, Input, Modal } from 'antd'

import { getErrorMessage } from '../../api/client'
import { useImportStudents } from './api'
import type { StudentImportResult } from './api'

const PLACEHOLDER =
  'Dán từ Excel các cột: Mã SV | Họ tên | Lớp | Email (tùy chọn)\nDTC235200016\tNguyễn Văn An\tCNTT K22A'

/** Bộ môn import tài khoản SV: thêm người chưa có, bỏ qua mã đã có (không sửa). */
export default function StudentImportModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { message } = AntApp.useApp()
  const mutation = useImportStudents()
  const [noiDung, setNoiDung] = useState('')
  const [matKhau, setMatKhau] = useState('')
  const [result, setResult] = useState<StudentImportResult | null>(null)

  const close = () => {
    setNoiDung('')
    setMatKhau('')
    setResult(null)
    onClose()
  }

  const submit = async () => {
    try {
      const res = await mutation.mutateAsync({ noi_dung: noiDung, mat_khau: matKhau })
      setResult(res)
      message.success(`Đã thêm ${res.tao} sinh viên, bỏ qua ${res.bo_qua} sinh viên đã có`)
    } catch (err) {
      message.error(getErrorMessage(err))
    }
  }

  return (
    <Modal
      open={open}
      title="Import sinh viên từ Excel"
      onCancel={close}
      width={680}
      footer={[
        <Button key="close" onClick={close}>
          Đóng
        </Button>,
        <Button
          key="import"
          type="primary"
          disabled={noiDung.trim().length === 0 || matKhau.length < 8}
          loading={mutation.isPending}
          onClick={submit}
        >
          Import
        </Button>,
      ]}
    >
      <p style={{ marginTop: 0 }}>
        Copy các cột <b>Mã SV, Họ tên, Lớp</b> (và <b>Email</b> nếu có) trong Excel rồi dán vào đây.
        Sinh viên đã có tài khoản (trùng mã) được <b>bỏ qua</b>, không bị sửa. Email bỏ trống thì
        dùng <code>mã@ictu.edu.vn</code>.
      </p>
      <Input.TextArea
        rows={10}
        value={noiDung}
        onChange={(e) => setNoiDung(e.target.value)}
        placeholder={PLACEHOLDER}
        aria-label="Danh sách sinh viên"
      />
      <div style={{ marginTop: 12 }}>
        <label htmlFor="mat-khau-ban-dau">Mật khẩu ban đầu cho sinh viên mới (tối thiểu 8 ký tự)</label>
        <Input.Password
          id="mat-khau-ban-dau"
          value={matKhau}
          onChange={(e) => setMatKhau(e.target.value)}
          autoComplete="new-password"
          style={{ marginTop: 4 }}
        />
      </div>
      {result && result.loi.length > 0 && (
        <Alert
          type="warning"
          showIcon
          style={{ marginTop: 12 }}
          message={`${result.loi.length} dòng không import được`}
          description={
            <ul style={{ margin: 0, paddingLeft: 18, maxHeight: 180, overflowY: 'auto' }}>
              {result.loi.map((l) => (
                <li key={l}>{l}</li>
              ))}
            </ul>
          }
        />
      )}
    </Modal>
  )
}
