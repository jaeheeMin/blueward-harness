CLASS zcl_sd_expiry_approval DEFINITION
  PUBLIC
  FINAL
  CREATE PUBLIC.

  PUBLIC SECTION.
    TYPES: BEGIN OF ty_approval_result,
             approval_required TYPE abap_bool,
             remaining_days    TYPE i,
             reason            TYPE string,
           END OF ty_approval_result.

    CONSTANTS c_threshold_days TYPE i VALUE 30.

    METHODS is_approval_required
      IMPORTING
        iv_material      TYPE matnr
        iv_plant         TYPE werks_d
        iv_batch         TYPE charg_d
        iv_discount_rate TYPE p LENGTH 5 DECIMALS 2
      RETURNING
        VALUE(rs_result) TYPE ty_approval_result.

ENDCLASS.


CLASS zcl_sd_expiry_approval IMPLEMENTATION.

  METHOD is_approval_required.
    CLEAR rs_result.
    rs_result-approval_required = abap_false.

    SELECT RemainingDays
      FROM zsd_i_expirystock
      WHERE Material = @iv_material
        AND Plant    = @iv_plant
        AND Batch    = @iv_batch
      INTO TABLE @DATA(lt_stock).

    IF lt_stock IS INITIAL.
      rs_result-reason = '유통기한 30일 이하 배치 재고가 없어 승인 대상이 아닙니다.'.
      RETURN.
    ENDIF.

    DATA(lv_remaining) = lt_stock[ 1 ]-RemainingDays.
    rs_result-remaining_days = lv_remaining.

    IF lv_remaining > c_threshold_days.
      rs_result-reason = |잔여 유통기한이 { c_threshold_days }일을 넘어 승인 대상이 아닙니다.|.
      RETURN.
    ENDIF.

    IF iv_discount_rate <= 0.
      rs_result-reason = '할인율이 0 이하라 승인 대상이 아닙니다.'.
      RETURN.
    ENDIF.

    rs_result-approval_required = abap_true.
    rs_result-reason = |잔여 유통기한 { lv_remaining }일 배치에 할인이 적용되어 영업팀장 승인이 필요합니다.|.
  ENDMETHOD.

ENDCLASS.
