@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '유통기한 임박 배치 재고 조회'
define view entity ZSD_I_EXPIRYSTOCK
  as select from I_StockQuantityCurrentValue_2 as Stock
    inner join I_Batch                             as Batch
      on  Batch.Material = Stock.Material
      and Batch.Batch    = Stock.Batch
{
  key Stock.Material,
  key Stock.Plant,
  key Stock.StorageLocation,
  key Stock.Batch,
  // 확인 필요: I_StockQuantityCurrentValue_2 의 재고 구분 필드 이름
  key Stock.InventoryStockType,
  // 확인 필요: 특수 재고 구분 필드 이름
  key Stock.InventorySpecialStockType,
  // 확인 필요: 재고 수량 필드 이름
  Stock.MatlWrhsStkQtyInMatlBaseUnit,
  // 확인 필요: 기본 단위 필드 이름
  Stock.MaterialBaseUnit,
  // 확인 필요: I_Batch 의 제조일 필드 이름
  Batch.ManufactureDate,
  // 확인 필요: I_Batch 의 유통기한 필드 이름
  Batch.ExpirationDate,
  dats_days_between($session.system_date, Batch.ExpirationDate) as RemainingDays
}
where Stock.Batch is not initial
  // 확인 필요: 재고 수량 필드 이름
  and Stock.MatlWrhsStkQtyInMatlBaseUnit > 0
  and dats_days_between($session.system_date, Batch.ExpirationDate) <= 30
