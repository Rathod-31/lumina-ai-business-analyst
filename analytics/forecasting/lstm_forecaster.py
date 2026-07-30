"""LSTM forecaster (6A.5) using PyTorch (lazy import).

Sequence length 30, hidden size 64, 2 layers, MinMax scaling, early stopping,
GPU optional. PyTorch is heavy, so the import is deferred; the module loads
without torch installed.
"""
from __future__ import annotations

from typing import List, Sequence

from analytics.forecasting.base import BaseForecaster, ForecastPoint, ForecastResult


class LSTMForecaster(BaseForecaster):
    name = "lstm"

    def __init__(self, granularity: str = "daily", seq_len: int = 30,
                 hidden_size: int = 64, num_layers: int = 2,
                 epochs: int = 50, patience: int = 5) -> None:
        super().__init__(granularity)
        self.seq_len = seq_len
        self.hidden_size = hidden_size
        self.num_layers = num_layers
        self.epochs = epochs
        self.patience = patience
        self._model = None
        self._scaler = None
        self._history: List[float] = []

    def _build(self):
        import torch
        import torch.nn as nn

        class _Net(nn.Module):
            def __init__(self, hidden, layers):
                super().__init__()
                self.lstm = nn.LSTM(1, hidden, layers, batch_first=True)
                self.fc = nn.Linear(hidden, 1)

            def forward(self, x):
                out, _ = self.lstm(x)
                return self.fc(out[:, -1, :])

        return _Net(self.hidden_size, self.num_layers)

    def fit(self, dates: Sequence[str], values: Sequence[float]):
        import numpy as np
        import torch
        from sklearn.preprocessing import MinMaxScaler
        y = np.array(list(map(float, values)), dtype="float32").reshape(-1, 1)
        self._scaler = MinMaxScaler().fit(y)
        ys = self._scaler.transform(y).flatten()
        seq = min(self.seq_len, max(2, len(ys) - 1))
        X, T = [], []
        for i in range(seq, len(ys)):
            X.append(ys[i - seq:i]); T.append(ys[i])
        if not X:
            raise ValueError("series too short for LSTM")
        Xt = torch.tensor(X).unsqueeze(-1); Tt = torch.tensor(T).unsqueeze(-1)
        self._model = self._build()
        opt = torch.optim.Adam(self._model.parameters(), lr=0.01)
        loss_fn = torch.nn.MSELoss()
        best, wait = float("inf"), 0
        for _ in range(self.epochs):
            opt.zero_grad(); out = self._model(Xt); loss = loss_fn(out, Tt)
            loss.backward(); opt.step()
            if loss.item() < best - 1e-5:
                best, wait = loss.item(), 0
            else:
                wait += 1
                if wait >= self.patience:
                    break
        self._history = list(ys)
        self._seq = seq
        return self

    def predict(self, periods: int) -> ForecastResult:
        import numpy as np
        import torch
        if self._model is None:
            raise RuntimeError("call fit() first")
        series = list(self._history)
        preds = []
        for _ in range(periods):
            x = torch.tensor(series[-self._seq:], dtype=torch.float32).reshape(1, self._seq, 1)
            with torch.no_grad():
                v = float(self._model(x)[0, 0])
            series.append(v); preds.append(v)
        inv = self._scaler.inverse_transform(np.array(preds).reshape(-1, 1)).flatten()
        std = float(np.std(inv)) if len(inv) > 1 else 0.0
        points = [ForecastPoint(f"t+{i+1}", float(inv[i]), float(inv[i]) - std, float(inv[i]) + std)
                  for i in range(periods)]
        return ForecastResult(model=self.name, points=points, meta={"seq_len": self._seq})
