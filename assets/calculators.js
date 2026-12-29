/* ==========================================================================
   US Stock Tools - Pure Financial Calculators Module
   Works in Browser (window.USStockCalc), Node/CommonJS, and JavaScriptCore
   ========================================================================== */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  root.USStockCalc = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  function toNum(v, fallback) {
    var n = Number(v);
    return Number.isFinite(n) ? n : (fallback || 0);
  }

  function clamp(v, min, max) {
    return Math.min(Math.max(v, min), max);
  }

  /**
   * 1. 해외주식 양도소득세 계산기 (한국 거주자 기준)
   * - 기본공제: 연 250만 원
   * - 세율: 양도소득세 20% + 지방소득세 2% = 총 22%
   * - 손익통산: 연간 양도차익 - 타 종목 양도차손 - 필요경비(선택)
   */
  function calculateOverseasStockTax(params) {
    var p = params || {};
    var mode = p.mode === 'usd' ? 'usd' : 'krw';
    var exchangeRate = Math.max(0, toNum(p.exchangeRate, 1400));
    var basicDeduction = 2500000;

    var grossGainKrw;
    var otherLossKrw;
    var feesKrw;

    if (mode === 'usd') {
      var gainUsd = Math.max(0, toNum(p.gainUsd, 0));
      var lossUsd = Math.max(0, toNum(p.lossUsd, 0));
      var feesUsd = Math.max(0, toNum(p.feesUsd, 0));
      var extraLossKrw = Math.max(0, toNum(p.otherLossKrw, 0));
      grossGainKrw = Math.round(gainUsd * exchangeRate);
      otherLossKrw = Math.round(lossUsd * exchangeRate) + Math.round(extraLossKrw);
      feesKrw = Math.round(feesUsd * exchangeRate);
    } else {
      grossGainKrw = Math.max(0, Math.round(toNum(p.gainKrw, 0)));
      otherLossKrw = Math.max(0, Math.round(toNum(p.otherLossKrw, 0)));
      feesKrw = Math.max(0, Math.round(toNum(p.feesKrw, 0)));
    }

    var netGainKrw = grossGainKrw - otherLossKrw - feesKrw;
    var appliedDeduction = netGainKrw > 0 ? Math.min(netGainKrw, basicDeduction) : 0;
    var taxableBase = Math.max(0, netGainKrw - basicDeduction);

    var incomeTax = Math.floor(taxableBase * 0.20);
    var localTax = Math.floor(taxableBase * 0.02);
    var totalTax = incomeTax + localTax;

    var netAfterTax = netGainKrw - totalTax;
    var effectiveTaxRate = netGainKrw > 0 ? (totalTax / netGainKrw) * 100 : 0;

    // 절세 팁: 세금을 0원으로 만들기 위해 연내 추가 실현이 필요한 손실 규모
    var lossNeededForZeroTax = Math.max(0, netGainKrw - basicDeduction);
    var remainingDeductionRoom = Math.max(0, basicDeduction - Math.max(0, netGainKrw));

    return {
      mode: mode,
      exchangeRate: exchangeRate,
      grossGainKrw: grossGainKrw,
      otherLossKrw: otherLossKrw,
      feesKrw: feesKrw,
      netGainKrw: netGainKrw,
      basicDeduction: basicDeduction,
      appliedDeduction: appliedDeduction,
      taxableBase: taxableBase,
      incomeTax: incomeTax,
      localTax: localTax,
      totalTax: totalTax,
      netAfterTax: netAfterTax,
      effectiveTaxRate: effectiveTaxRate,
      lossNeededForZeroTax: lossNeededForZeroTax,
      taxSavedIfHarvested: totalTax,
      remainingDeductionRoom: remainingDeductionRoom,
      isTaxFree: totalTax === 0
    };
  }

  /**
   * 2A. 미국주식 물타기 · 평단가 계산기
   */
  function calculateAverageDown(params) {
    var p = params || {};
    var currentQty = Math.max(0, toNum(p.currentQty, 0));
    var currentAvg = Math.max(0, toNum(p.currentAvg, 0));
    var addPrice = Math.max(0, toNum(p.addPrice, 0));
    var inputMode = p.inputMode === 'amount' ? 'amount' : 'qty';

    var addQty = 0;
    var addCost = 0;
    if (inputMode === 'amount') {
      addCost = Math.max(0, toNum(p.addAmount, 0));
      addQty = addPrice > 0 ? addCost / addPrice : 0;
    } else {
      addQty = Math.max(0, toNum(p.addQty, 0));
      addCost = addQty * addPrice;
    }

    var currentCost = currentQty * currentAvg;
    var totalQty = currentQty + addQty;
    var totalCost = currentCost + addCost;
    var newAvg = totalQty > 0 ? totalCost / totalQty : 0;

    var avgChange = currentAvg > 0 && totalQty > 0 ? newAvg - currentAvg : 0;
    var avgChangePct = currentAvg > 0 && totalQty > 0 ? (avgChange / currentAvg) * 100 : 0;

    // 추가 매수 단가(=현재가 가정) 기준 평가손익률 & 본전 회복 필요 상승률
    var currentReturnPct = newAvg > 0 && addPrice > 0 ? ((addPrice - newAvg) / newAvg) * 100 : 0;
    var breakevenRisePct =
      addPrice > 0 && newAvg > addPrice ? ((newAvg - addPrice) / addPrice) * 100 : 0;
    var prevBreakevenRisePct =
      addPrice > 0 && currentAvg > addPrice ? ((currentAvg - addPrice) / addPrice) * 100 : 0;

    return {
      inputMode: inputMode,
      currentQty: currentQty,
      currentAvg: currentAvg,
      currentCost: currentCost,
      addPrice: addPrice,
      addQty: addQty,
      addCost: addCost,
      totalQty: totalQty,
      totalCost: totalCost,
      newAvg: newAvg,
      avgChange: avgChange,
      avgChangePct: avgChangePct,
      currentReturnPct: currentReturnPct,
      breakevenRisePct: breakevenRisePct,
      prevBreakevenRisePct: prevBreakevenRisePct,
      breakevenReductionPct: Math.max(0, prevBreakevenRisePct - breakevenRisePct)
    };
  }

  /**
   * 2B. 목표 평단가 역산 계산기
   * (currentQty * currentAvg + requiredQty * currentPrice) / (currentQty + requiredQty) = targetAvg
   * => requiredQty = currentQty * (currentAvg - targetAvg) / (targetAvg - currentPrice)
   */
  function calculateTargetAverageReverse(params) {
    var p = params || {};
    var currentQty = Math.max(0, toNum(p.currentQty, 0));
    var currentAvg = Math.max(0, toNum(p.currentAvg, 0));
    var currentPrice = Math.max(0, toNum(p.currentPrice, 0));
    var targetAvg = Math.max(0, toNum(p.targetAvg, 0));

    if (currentQty <= 0 || currentAvg <= 0 || currentPrice <= 0 || targetAvg <= 0) {
      return {
        feasible: false,
        reason: '보유 수량, 현재 평단가, 현재 주가, 목표 평단가를 모두 0보다 크게 입력해 주세요.'
      };
    }

    if (Math.abs(targetAvg - currentAvg) < 1e-12) {
      return {
        feasible: true,
        direction: 'same',
        requiredQty: 0,
        requiredAmount: 0,
        totalQtyAfter: currentQty,
        totalCostAfter: currentQty * currentAvg,
        targetAvg: targetAvg,
        breakevenRisePct:
          currentPrice > 0 && targetAvg > currentPrice
            ? ((targetAvg - currentPrice) / currentPrice) * 100
            : 0,
        message: '목표 평단가가 현재 평단가와 같아 추가 매수가 필요하지 않습니다.'
      };
    }

    var isAveragingDown = currentPrice < currentAvg;
    var isAveragingUp = currentPrice > currentAvg;

    if (isAveragingDown) {
      if (targetAvg <= currentPrice) {
        return {
          feasible: false,
          reason:
            '목표 평단가는 현재 주가보다 높아야 달성할 수 있습니다. (현재 주가 이하로 낮추는 것은 수학적으로 불가능합니다.)'
        };
      }
      if (targetAvg > currentAvg) {
        return {
          feasible: false,
          reason:
            '현재 주가가 평단가보다 낮으므로 추가 매수 시 평단가는 내려갑니다. 현재 평단가보다 낮은 목표가를 입력해 주세요.'
        };
      }
    } else if (isAveragingUp) {
      if (targetAvg >= currentPrice) {
        return {
          feasible: false,
          reason:
            '현재 주가가 평단가보다 높을 때 목표 평단가는 현재 주가보다 낮아야 달성할 수 있습니다.'
        };
      }
      if (targetAvg < currentAvg) {
        return {
          feasible: false,
          reason:
            '현재 주가가 평단가보다 높아 추가 매수 시 평단가가 올라갑니다. 현재 평단가보다 높은 목표가를 입력해 주세요.'
        };
      }
    } else {
      return {
        feasible: false,
        reason: '현재 주가와 현재 평단가가 동일하여 추가 매수해도 평단가가 변하지 않습니다.'
      };
    }

    var requiredQty = (currentQty * (currentAvg - targetAvg)) / (targetAvg - currentPrice);
    var requiredAmount = requiredQty * currentPrice;
    var totalQtyAfter = currentQty + requiredQty;
    var totalCostAfter = currentQty * currentAvg + requiredAmount;
    var breakevenRisePct =
      targetAvg > currentPrice ? ((targetAvg - currentPrice) / currentPrice) * 100 : 0;

    return {
      feasible: true,
      direction: isAveragingDown ? 'down' : 'up',
      requiredQty: requiredQty,
      requiredWholeQty: Math.ceil(requiredQty),
      requiredAmount: requiredAmount,
      requiredWholeAmount: Math.ceil(requiredQty) * currentPrice,
      totalQtyAfter: totalQtyAfter,
      totalCostAfter: totalCostAfter,
      targetAvg: targetAvg,
      breakevenRisePct: breakevenRisePct
    };
  }

  /**
   * 3. 미국 ETF 배당금 · 복리 계산기 (DRIP ON vs OFF 동시 계산)
   * - 월 단위 복리 시뮬레이션
   * - 월 주가성장률 = (1 + annualPriceGrowth/100)^(1/12) - 1
   * - 월 배당수익률 = (annualDividendYield/100) / 12
   * - 미국 배당 원천징수세율 기본 15% 적용
   */
  function simulateDividendPath(params, dripEnabled) {
    var initialAmount = Math.max(0, toNum(params.initialAmount, 0));
    var monthlyContribution = Math.max(0, toNum(params.monthlyContribution, 0));
    var annualDividendYield = Math.max(0, toNum(params.annualDividendYield, 0));
    var annualPriceGrowth = clamp(toNum(params.annualPriceGrowth, 0), -50, 100);
    var years = clamp(Math.round(toNum(params.years, 10)), 1, 30);
    var taxRate = clamp(toNum(params.taxRate, 15), 0, 50);

    var monthlyGrowthRate = Math.pow(1 + annualPriceGrowth / 100, 1 / 12) - 1;
    var monthlyDivRate = (annualDividendYield / 100) / 12;
    var afterTaxFactor = 1 - taxRate / 100;

    var equity = initialAmount;
    var cashDividend = 0;
    var totalPrincipal = initialAmount;
    var cumulativeGrossDiv = 0;
    var cumulativeNetDiv = 0;

    var rows = [];
    for (var y = 1; y <= years; y++) {
      var yearGrossDiv = 0;
      var yearNetDiv = 0;

      for (var m = 1; m <= 12; m++) {
        equity = equity * (1 + monthlyGrowthRate);
        equity += monthlyContribution;
        totalPrincipal += monthlyContribution;

        var grossDiv = equity * monthlyDivRate;
        var netDiv = grossDiv * afterTaxFactor;

        yearGrossDiv += grossDiv;
        yearNetDiv += netDiv;
        cumulativeGrossDiv += grossDiv;
        cumulativeNetDiv += netDiv;

        if (dripEnabled) {
          equity += netDiv;
        } else {
          cashDividend += netDiv;
        }
      }

      var totalAsset = dripEnabled ? equity : equity + cashDividend;
      rows.push({
        year: y,
        principal: totalPrincipal,
        equity: equity,
        cashDividend: cashDividend,
        totalAsset: totalAsset,
        annualGrossDividend: yearGrossDiv,
        annualNetDividend: yearNetDiv,
        monthlyNetDividend: yearNetDiv / 12,
        cumulativeNetDividend: cumulativeNetDiv,
        totalProfit: totalAsset - totalPrincipal,
        yieldOnCost: totalPrincipal > 0 ? (yearNetDiv / totalPrincipal) * 100 : 0
      });
    }

    var finalRow = rows[rows.length - 1];
    return {
      drip: dripEnabled,
      years: years,
      taxRate: taxRate,
      rows: rows,
      finalRow: finalRow
    };
  }

  function calculateDividendCompounding(params) {
    var p = params || {};
    var dripOn = simulateDividendPath(p, true);
    var dripOff = simulateDividendPath(p, false);

    var combinedRows = dripOn.rows.map(function (onRow, idx) {
      var offRow = dripOff.rows[idx];
      return {
        year: onRow.year,
        principal: onRow.principal,
        dripOnAsset: onRow.totalAsset,
        dripOffAsset: offRow.totalAsset,
        dripOffEquity: offRow.equity,
        dripOffCash: offRow.cashDividend,
        dripOnAnnualNetDiv: onRow.annualNetDividend,
        dripOnMonthlyNetDiv: onRow.monthlyNetDividend,
        dripOffAnnualNetDiv: offRow.annualNetDividend,
        dripOffMonthlyNetDiv: offRow.monthlyNetDividend,
        dripOnCumulativeNetDiv: onRow.cumulativeNetDividend,
        dripOffCumulativeNetDiv: offRow.cumulativeNetDividend,
        dripOnYieldOnCost: onRow.yieldOnCost,
        dripOffYieldOnCost: offRow.yieldOnCost
      };
    });

    var activeDrip = p.drip !== false;
    var activeResult = activeDrip ? dripOn : dripOff;

    return {
      activeDrip: activeDrip,
      activeFinal: activeResult.finalRow,
      dripOn: dripOn,
      dripOff: dripOff,
      rows: combinedRows,
      assetAdvantageWithDrip: dripOn.finalRow.totalAsset - dripOff.finalRow.totalAsset,
      annualDivAdvantageWithDrip:
        dripOn.finalRow.annualNetDividend - dripOff.finalRow.annualNetDividend,
      monthlyDivAdvantageWithDrip:
        dripOn.finalRow.monthlyNetDividend - dripOff.finalRow.monthlyNetDividend
    };
  }

  /**
   * 4. ETF(QLD/QQQ, SCHD, SCHG) 추가매수 시그널 판정 로직 (scripts/update_signal.py 와 동일 규칙)
   */
  function evaluateEtfSignal(params) {
    var p = params || {};
    var basisTicker = p.basisTicker || 'QQQ';
    var price = toNum(p.price !== undefined ? p.price : p.qqqPrice, 0);
    var sma60 = p.sma60 === null || p.sma60 === undefined || p.sma60 === '' ? null : toNum(p.sma60, NaN);
    var sma120 = p.sma120 === null || p.sma120 === undefined || p.sma120 === '' ? null : toNum(p.sma120, NaN);
    var sma200 = p.sma200 === null || p.sma200 === undefined || p.sma200 === '' ? null : toNum(p.sma200, NaN);
    var vix = toNum(p.vix, 0);
    var fearGreed =
      p.fearGreed === null || p.fearGreed === undefined || p.fearGreed === ''
        ? null
        : toNum(p.fearGreed, NaN);
    var rsi14 =
      p.rsi14 === null || p.rsi14 === undefined || p.rsi14 === ''
        ? null
        : toNum(p.rsi14, NaN);

    var below60 = Number.isFinite(sma60) && sma60 > 0 && price < sma60;
    var below120 = Number.isFinite(sma120) && sma120 > 0 && price < sma120;
    var below200 = Number.isFinite(sma200) && sma200 > 0 && price < sma200;

    var belowLabels = [];
    if (below60) belowLabels.push('60일');
    if (below120) belowLabels.push('120일');
    if (below200) belowLabels.push('200일');

    var maMet = belowLabels.length > 0;
    var vixMet = vix >= 20;
    var fgMet = Number.isFinite(fearGreed) && fearGreed <= 45;
    var rsiMet = Number.isFinite(rsi14) && rsi14 <= 40;

    var conditions = [
      {
        id: 'ma',
        title: basisTicker + ' 이동평균선 하회',
        rule: '60/120/200일선 중 1개 이상 하회',
        current_value: belowLabels.length + '/3 하회',
        met: maMet,
        detail: maMet
          ? belowLabels.join('/') + ' 이동평균선 하회 (' + belowLabels.length + '/3개)'
          : '60/120/200일 이동평균선 모두 상회'
      },
      {
        id: 'vix',
        title: 'VIX 공포지수 20 이상',
        rule: 'VIX ≥ 20',
        current_value: vix.toFixed(2),
        met: vixMet,
        detail: vixMet
          ? 'VIX ' + vix.toFixed(2) + ' (변동성 확대 구간 ≥ 20)'
          : 'VIX ' + vix.toFixed(2) + ' (안정 구간 < 20)'
      },
      {
        id: 'fear_greed',
        title: 'CNN 공포·탐욕 지수 Fear 구간',
        rule: 'Fear & Greed ≤ 45',
        current_value: Number.isFinite(fearGreed) ? fearGreed.toFixed(1) : 'N/A',
        met: fgMet,
        detail: !Number.isFinite(fearGreed)
          ? 'CNN 공포·탐욕 지수 일시 조회 불가'
          : fgMet
            ? '점수 ' + fearGreed.toFixed(1) + ' (Fear 구간 ≤ 45)'
            : '점수 ' + fearGreed.toFixed(1) + ' (45 초과)'
      },
      {
        id: 'rsi14',
        title: basisTicker + ' RSI(14) 40 이하',
        rule: 'Wilder RSI(14) ≤ 40',
        current_value: Number.isFinite(rsi14) ? rsi14.toFixed(2) : 'N/A',
        met: rsiMet,
        detail: !Number.isFinite(rsi14)
          ? 'RSI(14) 데이터 부족'
          : rsiMet
            ? 'RSI(14) ' + rsi14.toFixed(2) + ' (과매도 근접 ≤ 40)'
            : 'RSI(14) ' + rsi14.toFixed(2) + ' (40 초과)'
      }
    ];

    var metCount = conditions.reduce(function (acc, item) {
      return acc + (item.met ? 1 : 0);
    }, 0);

    var isBuy = metCount >= 2;
    var signalLevel = 'neutral';
    var signalLabelKo = '관망 · 중립 구간';
    if (metCount >= 3) {
      signalLevel = 'strong_buy';
      signalLabelKo = '강력 추가매수 시그널';
    } else if (metCount === 2) {
      signalLevel = 'buy';
      signalLabelKo = '추가매수 시그널';
    } else if (metCount === 1) {
      signalLevel = 'watch';
      signalLabelKo = '관망 · 주의 구간';
    }

    return {
      basis_ticker: basisTicker,
      conditions: conditions,
      met_count: metCount,
      threshold: 2,
      signal: isBuy,
      signal_code: isBuy ? 'BUY' : 'HOLD',
      signal_level: signalLevel,
      signal_label_ko: signalLabelKo,
      below_sma60: below60,
      below_sma120: below120,
      below_sma200: below200,
      below_ma_count: belowLabels.length
    };
  }

  return {
    calculateOverseasStockTax: calculateOverseasStockTax,
    calculateAverageDown: calculateAverageDown,
    calculateTargetAverageReverse: calculateTargetAverageReverse,
    calculateDividendCompounding: calculateDividendCompounding,
    evaluateEtfSignal: evaluateEtfSignal,
    evaluateQldSignal: evaluateEtfSignal
  };
});
