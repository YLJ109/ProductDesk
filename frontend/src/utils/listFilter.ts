// 仅对完整读取且已授权的列表使用，分页接口由服务端过滤。
export function matchesKeyword(keyword: string, ...values: unknown[]): boolean {
  const query = keyword.trim().toLocaleLowerCase()
  return (
    !query ||
    values.some((value) =>
      String(value ?? '')
        .toLocaleLowerCase()
        .includes(query),
    )
  )
}
