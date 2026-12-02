export interface PendingActionHost {
  /**
   * チャットを開いて指示待ち状態にする。次にチャットへ送信されたテキストは
   * 通常のチャット発言としてではなく、run(instruction) として実行される。
   */
  beginPendingAction(label: string, run: (instruction: string) => Promise<void>): void;
}
