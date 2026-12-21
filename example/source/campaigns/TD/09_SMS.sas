data _null_;
    set wrk.clean;
    file "sms.txt";
    put cust_id;
run;
