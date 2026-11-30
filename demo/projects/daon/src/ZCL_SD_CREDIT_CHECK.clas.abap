CLASS zcl_sd_credit_check DEFINITION
  PUBLIC
  FINAL
  CREATE PUBLIC.

  PUBLIC SECTION.
    TYPES: BEGIN OF ty_credit_result,
             exceeded      TYPE abap_bool,
             credit_limit  TYPE p LENGTH 15 DECIMALS 2,
             open_exposure TYPE p LENGTH 15 DECIMALS 2,
             order_amount  TYPE p LENGTH 15 DECIMALS 2,
             exceed_amount TYPE p LENGTH 15 DECIMALS 2,
             currency      TYPE waers,
             reason        TYPE string,
           END OF ty_credit_result.

    METHODS check_credit_limit
      IMPORTING
        iv_customer     TYPE kunnr
        iv_sales_org    TYPE vkorg
        iv_order_amount TYPE p LENGTH 15 DECIMALS 2
        iv_currency     TYPE waers
      RETURNING
        VALUE(rs_result) TYPE ty_credit_result.

ENDCLASS.


CLASS zcl_sd_credit_check IMPLEMENTATION.

  METHOD check_credit_limit.
    CLEAR rs_result.
    rs_result-exceeded = abap_false.
    rs_result-order_amount = iv_order_amount.
    rs_result-currency = iv_currency.

    " 확인 필요: 릴리스된 신용 노출 CDS view 이름과 필드. 아래 ZSD_I_CreditExposure 는
    " 프로젝트에서 만든 인터페이스 뷰를 전제로 한 이름이므로 표준 뷰로 바꿀지 확인한다.
    SELECT Customer, CreditLimitAmount, OpenExposureAmount, Currency
      FROM zsd_i_creditexposure
      WHERE Customer = @iv_customer
        AND SalesOrganization = @iv_sales_org
      INTO TABLE @DATA(lt_credit).

    IF lt_credit IS INITIAL.
      rs_result-reason = |고객 { iv_customer } 의 신용한도 정보가 없어 한도 확인을 건너뜁니다.|.
      RETURN.
    ENDIF.

    DATA lv_credit_limit  TYPE p LENGTH 15 DECIMALS 2.
    DATA lv_open_exposure TYPE p LENGTH 15 DECIMALS 2.
    DATA lv_currency      TYPE waers.

    LOOP AT lt_credit ASSIGNING FIELD-SYMBOL(<ls_credit>).
      lv_credit_limit  = lv_credit_limit + <ls_credit>-CreditLimitAmount.
      lv_open_exposure = lv_open_exposure + <ls_credit>-OpenExposureAmount.
      IF lv_currency IS INITIAL.
        lv_currency = <ls_credit>-Currency.
      ENDIF.
    ENDLOOP.

    rs_result-credit_limit  = lv_credit_limit.
    rs_result-open_exposure = lv_open_exposure.

    IF lv_currency IS NOT INITIAL AND lv_currency <> iv_currency.
      rs_result-reason = |신용한도 통화 { lv_currency } 와 주문 통화 { iv_currency } 가 달라 환산이 필요합니다.|.
      RETURN.
    ENDIF.

    IF lv_credit_limit <= 0.
      rs_result-reason = '신용한도가 설정되지 않아 경고 대상이 아닙니다.'.
      RETURN.
    ENDIF.

    DATA(lv_new_exposure) = lv_open_exposure + iv_order_amount.
    IF lv_new_exposure <= lv_credit_limit.
      rs_result-reason = |주문 후 노출 { lv_new_exposure } 이 신용한도 { lv_credit_limit } 이내입니다.|.
      RETURN.
    ENDIF.

    rs_result-exceeded = abap_true.
    rs_result-exceed_amount = lv_new_exposure - lv_credit_limit.
    rs_result-reason = |주문 후 노출 { lv_new_exposure } 이 신용한도 { lv_credit_limit } 을 { rs_result-exceed_amount } 초과합니다.|.
  ENDMETHOD.

ENDCLASS.
