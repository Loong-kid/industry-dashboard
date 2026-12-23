// 표 머리글 정렬 공통 규칙: 1번째 클릭 → 2번째 클릭은 반대 방향 → 3번째 클릭은 처음 화면의 기본 순서.
// 새 표도 직접 방향을 뒤집지 말고 이 함수를 쓴다. first = 그 열을 처음 눌렀을 때의 방향(1 오름차순, -1 내림차순).
globalThis.nextTableSort = (current, key, first, initial) => {
  if (current.key !== key) return { key, dir: first };
  if (current.dir === first) return { key, dir: -first };
  // 기본 정렬이 이 열의 반대 방향이면 이미 기본 순서이므로 다시 처음 방향으로 간다.
  return initial.key === key && initial.dir === current.dir ? { key, dir: first } : { ...initial };
};
